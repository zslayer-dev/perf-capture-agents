"""LLM을 부르지 않는 시험. 실제 캡처와 가짜 워커를 쓴다."""
import json
from pathlib import Path

import pytest

import baseline
from compare import score, truth
from graph import build_graph, normalize_tasks, run_team
from perfdata import Capture, hitch_first, order_tickets
from review import check_finding
from schema import Finding, Plan, Task, Ticket, TicketList, WorkerReport
from tools import make_tools

DATA = Path(__file__).parents[1] / "data"
ANSWERS = json.loads((DATA / "answers.json").read_text(encoding="utf-8"))
U = {"input": 10, "cached": 0, "output": 5}


@pytest.fixture(scope="module")
def caps():
    return {n: Capture(DATA / n) for n in ANSWERS}


def finding(cap, seg="S1", cause="actor_tick", columns=("Exclusive/GameThread/TickActors",), **change):
    ev = [cap.stats(c, cap.segment(seg)) for c in columns]
    for e in ev:
        e.update(change)
    return Finding(segment_id=seg, cause=cause, explanation="설명", evidence=ev, next_check="확인")


@pytest.mark.parametrize("name", ANSWERS)
def test_segments_match_planted_windows(caps, name):
    """심은 부하마다 구간이 있고, 심지 않은 구간은 없다."""
    cap = caps[name]
    windows = {tuple(a["frames"]) for a in ANSWERS[name] if a.get("over_budget", True)}
    assert len(cap.segments) == len(windows)
    for a, b in windows:
        assert any((s.kind == "hitch") == (a == b) and abs(s.first - a) <= 3 and abs(s.last - b) <= 3 for s in cap.segments)


def test_hitch_inside_slow_segment_is_separate(caps):
    """느린 구간 한가운데의 멈춤을 따로 찾고, 바로 앞 프레임과 비교한다."""
    cap = caps["capture_j.csv"]
    hitch, slow = cap.segment("H1"), cap.segment("S1")
    assert slow.first < hitch.first == hitch.last < slow.last
    assert cap.baseline("Exclusive/GameThread/TickActors", hitch) > 15   # 멈춤 앞도 틱 때문에 느렸다
    assert cap.baseline("Exclusive/GameThread/TickActors", slow) < 1


def test_hitch_reads_columns_recorded_one_frame_late(caps):
    cap = caps["capture_g.csv"]
    assert cap.stats("GameThreadTime", cap.segment("H2"))["segment"] > 100


def test_hitch_tickets_come_first(caps):
    cap = caps["capture_g.csv"]
    ticket = lambda *ids: {"title": ids[0], "findings": [{"segment_id": i} for i in ids]}
    mixed = [ticket("S1"), ticket("H2"), ticket("S2"), ticket("H1")]
    assert hitch_first(cap, mixed) is False
    assert [t["title"] for t in order_tickets(cap, mixed)] == ["H1", "H2", "S1", "S2"]
    assert hitch_first(cap, order_tickets(cap, mixed)) is True
    assert hitch_first(cap, [ticket("S1")]) is None


def test_captures_hold_no_answers_or_identity():
    for name in ANSWERS:
        text = (DATA / name).read_text(encoding="utf-8").lower()
        for word in ("labcase", "loginid", "commandline", "c:\\"):
            assert word not in text


def test_review_accepts_correct_evidence(caps):
    assert check_finding(caps["capture_b.csv"], finding(caps["capture_b.csv"])) == []


def test_review_rejects_wrong_number(caps):
    assert "CSV" in check_finding(caps["capture_b.csv"], finding(caps["capture_b.csv"], segment=99.0))[0]


def test_review_rejects_wait_only_evidence(caps):
    cap = caps["capture_c.csv"]
    f = finding(cap, cause="resolution_post", columns=("Exclusive/GameThread/EventWait", "RenderThreadTime"))
    assert any("기다린 시간" in p for p in check_finding(cap, f))


def test_review_rejects_cause_in_idle_area(caps):
    assert any("주된 원인" in p for p in check_finding(caps["capture_c.csv"], finding(caps["capture_c.csv"])))


def test_review_rejects_unknown_without_looking(caps):
    cap = caps["capture_b.csv"]
    assert check_finding(cap, finding(cap, cause="unknown", columns=()))
    assert check_finding(cap, finding(cap, cause="unknown")) == []


def test_review_rejects_foreign_language(caps):
    cap = caps["capture_b.csv"]
    f = finding(cap).model_copy(update={"next_check": "Проверить GPUTime"})
    assert any("한국어" in p for p in check_finding(cap, f))


def test_tools_report_bad_input(caps):
    top, stats, *_ = make_tools(caps["capture_b.csv"])
    assert "없는 구간" in top.invoke({"type": "tool_call", "id": "1", "name": "top_changes", "args": {"segment_id": "S9", "kind": "ms"}}).content
    assert "없는 열" in stats.invoke({"segment_id": "S1", "columns": ["Nope"]})


@pytest.mark.parametrize("text, message", [
    ("", "프레임 기록"),
    ("EVENTS,FrameTime\n", "프레임 기록"),
    ("EVENTS,FrameTime\n[Platform],Windows\n", "프레임 기록"),
    ("name,price\napple,3\n", "FrameTime"),
    ("EVENTS,FrameTime\n,16.6\n,abc\n", "숫자가 아닌"),
    ("EVENTS,FrameTime\n,16.6\n,nan\n", "숫자가 아닌"),
])
def test_unusable_csv_is_an_error(tmp_path, text, message):
    path = tmp_path / "bad.csv"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        Capture(path)


def test_plan_is_repaired():
    t = [{"title": "a", "segment_ids": ["S1", "S9"], "instruction": ""}, {"title": "b", "segment_ids": ["S1"], "instruction": ""}]
    assert [x["segment_ids"] for x in normalize_tasks(t, ["S1", "S2"])] == [["S1"], ["S2"]]
    ids = [f"S{i}" for i in range(1, 10)]
    out = normalize_tasks([], ids)
    assert len(out) == 6 and sorted(s for x in out for s in x["segment_ids"]) == ids


def fake_graph(work):
    def plan(cap):
        return Plan(tasks=[Task(title=s.id, segment_ids=[s.id], instruction="") for s in cap.segments]), U

    def synth(findings):
        return TicketList(tickets=[Ticket(title="x", finding_ids=[f["id"]], why="") for f in findings[:1]]), U
    return build_graph(plan, work, synth)


def test_retry_only_failed_task_and_only_once():
    seen = []

    def work(cap, task, others, feedback):
        seen.append((task["segment_ids"][0], bool(feedback)))
        change = {"segment": 1.0} if task["segment_ids"] == ["S1"] else {}
        cause, col = ("garbage_collection", "Exclusive/GameThread/GarbageCollection") if task["segment_ids"] == ["H1"] else ("actor_tick", "Exclusive/GameThread/TickActors")
        return WorkerReport(findings=[finding(cap, task["segment_ids"][0], cause, (col,), **change)], not_found=""), U, 2
    r = run_team(DATA / "capture_d.csv", fake_graph(work))
    assert sorted(seen) == [("H1", False), ("S1", False), ("S1", True)]
    status = {f["segment_id"]: f["status"] for t in r["tickets"] for f in t["findings"]}
    assert status == {"S1": "확인 필요", "H1": "점검 통과"}   # 종합에서 빠진 분석도 덧붙는다
    assert r["tool_calls"] == 6 and r["usage"]["input"] == 50


def test_failed_worker_does_not_stop_team():
    def work(cap, task, others, feedback):
        if task["segment_ids"] == ["S1"]:
            raise RuntimeError("boom")
        return WorkerReport(findings=[finding(cap, "H1", "garbage_collection", ("Exclusive/GameThread/GarbageCollection",))], not_found=""), U, 1
    r = run_team(DATA / "capture_d.csv", fake_graph(work))
    assert [f["segment_id"] for t in r["tickets"] for f in t["findings"]] == ["H1"]
    assert sum(bool(x["error"]) for x in r["runs"]) == 2


def screen(monkeypatch, result):
    """데모 화면에서 "분석 실행"을 눌렀을 때 result가 나온 것처럼 꾸민다."""
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setattr("graph.run_team", lambda path: result)
    at = AppTest.from_file(str(DATA.parent / "app.py"), default_timeout=60).run()
    next(b for b in at.button if b.label == "분석 실행").click()
    at.run()
    assert not at.exception
    return at


def test_all_workers_failed_is_not_shown_as_clean(monkeypatch):
    def work(cap, task, others, feedback):
        raise RuntimeError("boom")
    r = run_team(DATA / "capture_d.csv", fake_graph(work))
    at = screen(monkeypatch, r)
    assert r["tickets"] == [] and not at.success
    assert any("분석하지 못했습니다" in e.value for e in at.error)


def test_unanalyzed_segments_are_listed(monkeypatch):
    def work(cap, task, others, feedback):
        if task["segment_ids"] == ["S1"]:
            raise RuntimeError("boom")
        return WorkerReport(findings=[finding(cap, "H1", "garbage_collection", ("Exclusive/GameThread/GarbageCollection",))], not_found=""), U, 1
    at = screen(monkeypatch, run_team(DATA / "capture_d.csv", fake_graph(work)))
    assert any("분석하지 못한 구간" in w.value and "S1" in w.value and "H1" not in w.value for w in at.warning)


def test_clean_capture_is_shown_as_clean(monkeypatch):
    at = screen(monkeypatch, run_team(DATA / "capture_a.csv", fake_graph(None)))
    assert at.success and not at.error and not at.warning


def test_clean_capture_skips_llm():
    r = run_team(DATA / "capture_a.csv", fake_graph(None))
    assert r["tickets"] == [] and r["usage"]["input"] == 0


def test_score_counts_found_and_wrong(caps):
    cap = caps["capture_e.csv"]
    assert len(truth(cap, ANSWERS["capture_e.csv"])) == 2
    f = finding(cap).model_dump()
    s = score(cap, ANSWERS["capture_e.csv"], {"tickets": [{"findings": [f, {**f, "cause": "physics"}]}]})
    assert (s["found"], s["planted"], s["wrong"]) == (1, 2, 1)


def test_rule_runs_on_every_capture():
    for name in ANSWERS:
        baseline.run_rule(DATA / name)
