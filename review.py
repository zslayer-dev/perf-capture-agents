"""워커가 낸 분석을 코드로 점검한다."""
import re

from perfdata import BUDGET_MS, Capture

WAIT_WORDS = ("Wait", "Idle", "StartDelay")
TOTALS = ("FrameTime", "GameThreadTime", "RenderThreadTime", "RHIThreadTime", "GPUTime")
GAME_THREAD = {"actor_tick", "animation", "physics", "garbage_collection", "loading"}
NEAR_BUDGET = BUDGET_MS * 0.75   # 이보다 짧은 영역은 예산 초과의 주된 원인이 되기 어렵다


def matches(claimed, actual):
    return abs(claimed - actual) <= max(0.05, abs(actual) * 0.02)


def check_evidence(cap: Capture, finding):
    """근거마다 (맞음, 문제 설명)을 돌려준다."""
    seg = cap.segment(finding.segment_id)
    out = []
    for e in finding.evidence:
        if seg is None or e.column not in cap.columns:
            out.append((False, f"CSV에 없는 열: {e.column}"))
            continue
        s = cap.stats(e.column, seg)
        ok = matches(e.segment, s["segment"]) and matches(e.baseline, s["baseline"])
        out.append((ok, "" if ok else f"{e.column}: 보고 {e.baseline}->{e.segment}, CSV {s['baseline']}->{s['segment']}"))
    return out


def check_finding(cap: Capture, finding):
    seg = cap.segment(finding.segment_id)
    if seg is None:
        return [f"없는 구간: {finding.segment_id}"]
    problems = [why for ok, why in check_evidence(cap, finding) if not ok]
    if not all(re.search("[가-힣]", text) for text in (finding.explanation, finding.next_check)):
        problems.append("설명이나 다음 확인을 한국어로 쓰지 않았다")
    if finding.cause == "unknown":
        return problems if finding.evidence else problems + ["조회한 수치 없이 판단 불가로 끝냈다. top_changes부터 확인한다"]
    names = [e.column for e in finding.evidence]
    if not names:
        problems.append("근거가 없다")
    elif all(any(w in n for w in WAIT_WORDS) or n in TOTALS for n in names):
        problems.append("근거가 기다린 시간이나 전체 시간뿐이라 원인을 보여 주지 못한다")

    value = {c: cap.value(c, seg) for c in TOTALS if c in cap.columns}
    gpu, render = value.get("GPUTime", 0), max(value.get("RenderThreadTime", 0), value.get("RHIThreadTime", 0))
    if finding.cause in GAME_THREAD:
        if value["GameThreadTime"] < NEAR_BUDGET:
            problems.append(f"게임 스레드는 {value['GameThreadTime']:.1f}ms뿐이라 주된 원인이 되기 어렵다")
    elif max(gpu, render) < NEAR_BUDGET:
        problems.append(f"GPU {gpu:.1f}ms, 렌더 스레드 {render:.1f}ms라 주된 원인이 되기 어렵다")
    elif finding.cause == "draw_calls" and gpu >= render * 0.85:
        problems.append("렌더 스레드 시간의 대부분이 GPU를 기다린 시간이다")
    return problems


def check_report(cap: Capture, segment_ids, findings):
    problems = [f"[{f.segment_id} {f.cause}] {p}" for f in findings for p in check_finding(cap, f)]
    missing = [s for s in segment_ids if s not in {f.segment_id for f in findings}]
    return problems + [f"맡은 구간 {s}의 분석이 없다" for s in missing]
