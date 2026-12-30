"""비교 대상: 같은 모델과 도구를 쓰는 단일 에이전트, 그리고 LLM을 쓰지 않는 단순 규칙."""
import time

import agents
from llm import cost
from perfdata import BUDGET_MS, Capture, hitch_first, order_tickets
from review import WAIT_WORDS

NO_USAGE = {"input": 0, "cached": 0, "output": 0}


def run_single(path, tool_calls):
    t0 = time.time()
    cap = Capture(path)
    tickets, usage, used = [], NO_USAGE, 0
    if cap.segments:
        report, usage, used = agents.single(cap, max(tool_calls, 1))
        tickets = [t.model_dump() for t in report.tickets]
    return {"kind": "single", "tickets": order_tickets(cap, tickets), "llm_order_ok": hitch_first(cap, tickets), "tool_calls": used, "budget": tool_calls, "usage": usage, "cost": cost(usage), "seconds": time.time() - t0}


# 열 이름에 이 단어가 있으면 그 원인으로 본다. 심은 병목을 아는 상태에서 만든 표라 규칙에 유리하다
KEYWORDS = [("GarbageCollection", "garbage_collection"), ("TickActors", "actor_tick"), ("Physics", "physics"), ("Animation", "animation"),
            ("AsyncLoading", "loading"), ("Shadow", "shadows_lights"), ("Lights", "shadows_lights"),
            ("TemporalSuperResolution", "resolution_post"), ("Postprocessing", "resolution_post"), ("Basepass", "draw_calls"),
            ("BeginOcclusionTests", "draw_calls")]


def run_rule(path):
    t0 = time.time()
    cap = Capture(path)
    tickets = []
    for seg in cap.segments:
        rows = [s for s in cap.top_changes(seg, "ms", 40) if not any(w in s["column"] for w in WAIT_WORDS)]
        for area, prefix in (("GameThreadTime", "Exclusive/GameThread/"), ("GPUTime", "GPU/")):
            if area == "GameThreadTime" and cap.value(area, seg) < BUDGET_MS * 0.75:
                continue
            if area == "GPUTime" and cap.value("GameThreadTime", seg) >= BUDGET_MS * 0.75 > cap.value("GPUTime", seg):
                continue
            hit = next(((s, cause) for s in rows if s["column"].startswith(prefix) for word, cause in KEYWORDS if word in s["column"]), None)
            s, cause = hit or (None, "unknown")
            tickets.append({"title": cause, "why": "", "findings": [{"segment_id": seg.id, "cause": cause, "explanation": "", "next_check": "",
                                                                      "evidence": [s] if s else []}]})
    return {"kind": "rule", "tickets": order_tickets(cap, tickets), "tool_calls": 0, "usage": NO_USAGE, "cost": 0.0, "seconds": time.time() - t0}
