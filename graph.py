"""성능 캡처 분석 팀: measure -> plan -> worker(동시에) -> review -> (한 번만 다시) -> synthesize"""
import operator
import time
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

import agents
from llm import add_usage, cost
from perfdata import Capture, hitch_first, order_tickets
from review import check_report
from schema import Finding

MAX_TASKS = 6
MAX_ATTEMPTS = 2   # 처음 한 번 + 다시 맡기기 한 번
NO_USAGE = {"input": 0, "cached": 0, "output": 0}


class State(TypedDict, total=False):
    cap: Capture
    started: float
    tasks: list[dict]
    runs: Annotated[list[dict], operator.add]    # 워커가 돌려준 기록. 다시 맡긴 것도 덮어쓰지 않고 쌓는다
    reviews: Annotated[list[dict], operator.add]
    calls: Annotated[list[dict], operator.add]   # 코디네이터의 사용량
    tickets: list[dict]
    llm_order_ok: bool | None   # 코드가 순서를 고치기 전에 멈춤이 이미 앞에 있었는가


def normalize_tasks(tasks, segment_ids):
    """LLM이 낸 계획을 코드로 보정한다: 모든 구간이 한 번씩, 과제는 MAX_TASKS개까지."""
    seen, out = set(), []
    for t in tasks:
        ids = [s for s in dict.fromkeys(t["segment_ids"]) if s in segment_ids and s not in seen]
        seen.update(ids)
        if ids:
            out.append({**t, "segment_ids": ids})
    out += [{"title": f"{s} 분석", "segment_ids": [s], "instruction": "예산을 넘은 원인을 찾는다."} for s in segment_ids if s not in seen]
    for extra in out[MAX_TASKS:]:
        out[MAX_TASKS - 1]["segment_ids"] += extra["segment_ids"]
        out[MAX_TASKS - 1]["instruction"] += " / " + extra["instruction"]
    return [{**t, "id": f"T{n}"} for n, t in enumerate(out[:MAX_TASKS], 1)]


def latest(runs):
    out = {}
    for r in sorted(runs, key=lambda r: r["attempt"]):
        out[r["task_id"]] = r
    return [out[k] for k in sorted(out)]


def build_graph(plan=agents.plan, work=agents.work, synthesize=agents.synthesize):
    def plan_node(state):
        t0 = time.time()
        result, usage = plan(state["cap"])
        tasks = normalize_tasks([t.model_dump() for t in result.tasks], [s.id for s in state["cap"].segments])
        return {"tasks": tasks, "calls": [{"step": "plan", "start": t0 - state["started"], "end": time.time() - state["started"], "usage": usage}]}

    def send(state, tasks, attempt, feedback):
        return [Send("worker", {"cap": state["cap"], "started": state["started"], "task": t, "attempt": attempt,
                                "others": [s for o in state["tasks"] if o["id"] != t["id"] for s in o["segment_ids"]],
                                "feedback": feedback.get(t["id"], [])}) for t in tasks]

    def worker(job):
        t0 = time.time()
        run = {"task_id": job["task"]["id"], "attempt": job["attempt"], "feedback": job["feedback"], "findings": [],
               "not_found": "", "error": "", "tool_calls": 0, "usage": NO_USAGE}
        try:
            report, run["usage"], run["tool_calls"] = work(job["cap"], job["task"], job["others"], job["feedback"])
            run["findings"] = [f.model_dump() for f in report.findings if f.segment_id in job["task"]["segment_ids"]]
            run["not_found"] = report.not_found
        except Exception as e:   # 워커 하나가 실패해도 나머지 결과로 계속한다
            run["error"] = f"{type(e).__name__}: {e}"[:300]
        return {"runs": [{**run, "start": t0 - job["started"], "end": time.time() - job["started"]}]}

    def review(state):
        done = {(r["task_id"], r["attempt"]) for r in state.get("reviews", [])}
        tasks = {t["id"]: t for t in state["tasks"]}
        out = []
        for r in latest(state["runs"]):
            if (r["task_id"], r["attempt"]) in done:
                continue
            problems = [f"실행 실패: {r['error']}"] if r["error"] else check_report(
                state["cap"], tasks[r["task_id"]]["segment_ids"], [Finding(**f) for f in r["findings"]])
            out.append({"task_id": r["task_id"], "attempt": r["attempt"], "problems": problems})
        return {"reviews": out}

    def after_review(state):
        last = {}
        for r in state["reviews"]:
            last[r["task_id"]] = r
        again = {k: r["problems"] for k, r in last.items() if r["problems"] and r["attempt"] < MAX_ATTEMPTS}
        return send(state, [t for t in state["tasks"] if t["id"] in again], MAX_ATTEMPTS, again) or "synthesize"

    def synthesize_node(state):
        t0 = time.time()
        bad = {(r["task_id"], r["attempt"]): r["problems"] for r in state["reviews"] if r["problems"]}
        findings = []
        for r in latest(state["runs"]):
            problems = bad.get((r["task_id"], r["attempt"]), [])
            for f in r["findings"]:
                mine = [p for p in problems if p.startswith(f"[{f['segment_id']} {f['cause']}]")]
                seg = state["cap"].segment(f["segment_id"])
                findings.append({"id": f"F{len(findings) + 1}", **f, "status": "확인 필요" if mine else "점검 통과", "problems": mine,
                                 "frames": seg.length, "frame_ms": state["cap"].stats("FrameTime", seg)["segment"]})
        if not findings:
            return {"tickets": []}
        result, usage = synthesize(findings)
        # 근거 수치는 LLM이 다시 쓰지 않고 코드가 워커의 분석에서 그대로 붙인다
        by_id, used, tickets = {f["id"]: f for f in findings}, set(), []
        for t in result.tickets:
            ids = [i for i in t.finding_ids if i in by_id and i not in used]
            used.update(ids)
            if ids:
                tickets.append({"title": t.title, "why": t.why, "findings": [by_id[i] for i in ids]})
        tickets += [{"title": f"{f['segment_id']} 확인", "why": "종합에서 빠져 코드가 덧붙였다.", "findings": [f]} for i, f in by_id.items() if i not in used]
        return {"tickets": order_tickets(state["cap"], tickets), "llm_order_ok": hitch_first(state["cap"], tickets), "calls": [{"step": "synthesize", "start": t0 - state["started"], "end": time.time() - state["started"], "usage": usage}]}

    g = StateGraph(State)
    g.add_node("measure", lambda s: {"tickets": []})
    g.add_node("plan", plan_node)
    g.add_node("worker", worker)
    g.add_node("review", review)
    g.add_node("synthesize", synthesize_node)
    g.add_edge(START, "measure")
    g.add_conditional_edges("measure", lambda s: "plan" if s["cap"].segments else END, ["plan", END])
    g.add_conditional_edges("plan", lambda s: send(s, s["tasks"], 1, {}), ["worker"])
    g.add_edge("worker", "review")
    g.add_conditional_edges("review", after_review, ["worker", "synthesize"])
    g.add_edge("synthesize", END)
    return g.compile()


def run_team(path, graph=None):
    t0 = time.time()
    cap = Capture(path)
    s = (graph or build_graph()).invoke({"cap": cap, "started": t0, "runs": [], "reviews": [], "calls": []}, {"max_concurrency": MAX_TASKS})
    usage = add_usage([r["usage"] for r in s["runs"]] + [c["usage"] for c in s["calls"]])
    return {"kind": "team", "segments": [vars(x) for x in cap.segments], "tasks": s.get("tasks", []), "runs": s["runs"], "reviews": s["reviews"],
            "calls": s["calls"], "tickets": s["tickets"], "llm_order_ok": s.get("llm_order_ok"), "tool_calls": sum(r["tool_calls"] for r in s["runs"]),
            "usage": usage, "cost": cost(usage), "seconds": time.time() - t0}
