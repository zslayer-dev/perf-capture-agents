"""LLM을 부르는 부분: 기획, 워커, 종합, 단일 에이전트."""
import json

from langchain.agents import create_agent
from langchain.agents.middleware import ToolCallLimitMiddleware
from langchain.agents.structured_output import ProviderStrategy

from llm import model, usage_of
from perfdata import BUDGET_MS, HITCH_LOOKBACK, HITCH_MS
from schema import CAUSE_KO, Plan, SingleReport, TicketList, WorkerReport
from tools import make_tools

CALLS_PER_SEGMENT = 6
RANKING = """순간 멈춤(H로 시작하는 구간)을 다루는 작업을 먼저, 긴 것부터 둔다. 그다음은 예산을 넘긴 시간과 이어진 프레임 수를 함께 보고 정한다.
- 순간 멈춤과 느린 구간은 원인이 같아 보여도 한 작업으로 묶지 않는다."""

DOMAIN = f"""언리얼 엔진 CSV 프로파일러 캡처를 분석한다. 프레임 예산은 {BUDGET_MS:.1f}ms다.
- 구간은 두 종류다. H는 한 프레임이 {HITCH_MS}ms를 넘은 순간 멈춤이고 평소 값은 바로 앞 {HITCH_LOOKBACK}프레임이다. S는 예산을 넘은 상태가 이어진 구간이고 평소 값은 예산 안에 든 프레임이다.
- 게임 스레드, 렌더 스레드, GPU는 서로를 기다린다. 이름에 Wait, Idle, StartDelay가 있는 열은 기다린 시간이지 원인이 아니다.
- 한 구간에 원인이 둘 이상이면 각각 따로 적는다. 근거가 부족한 원인은 적지 않는다.
- 원인 종류: {", ".join(f"{k}({v})" for k, v in CAUSE_KO.items())}
- 쓸 수 있는 도구는 top_changes, column_stats, find_columns, events뿐이다. 구간마다 top_changes부터 본다.
- 근거 수치는 도구가 돌려준 값을 그대로 옮긴다. 기억이나 짐작으로 쓰지 않는다.
- 글은 한국어로 쓴다."""


def describe(cap, segments):
    return json.dumps([{"id": s.id, "kind": s.kind, "frames": [s.first, s.last], "length": s.length, "summary_ms": cap.summary(s)} for s in segments],
                      ensure_ascii=False)


def _structured(schema, system, user):
    out = model().with_structured_output(schema, method="json_schema", include_raw=True).invoke([("system", system), ("user", user)])
    if out["parsed"] is None:
        raise ValueError(f"형식에 맞지 않는 응답: {out['parsing_error']}")
    return out["parsed"], usage_of([out["raw"]])


def _agent(cap, system, user, schema, limit):
    # 구조화 출력은 ProviderStrategy로 받아 도구 호출 횟수에 들어가지 않게 한다
    agent = create_agent(model(), make_tools(cap), system_prompt=system, response_format=ProviderStrategy(schema),
                         middleware=[ToolCallLimitMiddleware(run_limit=limit)])
    result = agent.invoke({"messages": [("user", user)]}, {"recursion_limit": 4 * limit + 20})
    messages = result["messages"]
    calls = [{"tool": m.name, "status": m.status} for m in messages if m.type == "tool"]
    return result["structured_response"], usage_of(messages), sum(c["status"] == "success" for c in calls)


def plan(cap):
    system = DOMAIN + """
너는 코디네이터다. 예산을 넘은 구간을 보고 분석 과제로 나눈다.
- 구간마다 과제 하나가 기본이다. 종류와 요약 수치의 모양이 거의 같은 구간은 한 과제로 묶는다.
- 과제는 6개를 넘지 않는다. 모든 구간이 정확히 한 과제에 들어가야 한다.
- 지시에는 어느 영역을 먼저 볼지와 확인할 것을 적는다. 원인을 단정하지 않는다."""
    return _structured(Plan, system, describe(cap, cap.segments))


def work(cap, task, others, feedback):
    limit = CALLS_PER_SEGMENT * len(task["segment_ids"])   # 묶인 구간이 많으면 그만큼 더 준다
    system = DOMAIN + f"""
너는 워커다. 맡은 구간의 원인 후보를 찾는다. 도구는 모두 합쳐 {limit}번까지 쓸 수 있다.
맡지 않은 구간은 분석하지 않는다."""
    user = (f"과제: {task['title']}\n지시: {task['instruction']}\n"
            f"맡은 구간: {describe(cap, [cap.segment(s) for s in task['segment_ids']])}\n다른 워커가 맡은 구간: {others}")
    if feedback:
        user += "\n\n지난 분석이 점검에서 걸렸다. 아래 문제를 고쳐 처음부터 다시 분석한다.\n- " + "\n- ".join(feedback)
    return _agent(cap, system, user, WorkerReport, limit)


def synthesize(findings):
    system = f"""너는 코디네이터다. 워커들의 분석을 최적화 작업 목록으로 묶는다. 한국어로 쓴다.
- 원인이 같아 한 번에 고칠 수 있는 분석은 작업 하나로 묶는다. 모든 분석이 정확히 한 작업에 들어가야 한다.
- {RANKING}
- 분석에 없는 사실이나 수치를 더하지 않는다. status가 확인 필요인 분석은 그렇다고 밝힌다."""
    return _structured(TicketList, system, json.dumps(findings, ensure_ascii=False))


def single(cap, limit):
    system = DOMAIN + f"""
너는 혼자서 모든 구간을 분석하고 최적화 작업 목록까지 만든다. 도구는 모두 합쳐 {limit}번까지 쓸 수 있다.
- 원인이 같아 한 번에 고칠 수 있는 분석은 작업 하나로 묶는다.
- {RANKING}"""
    return _agent(cap, system, "예산을 넘은 구간: " + describe(cap, cap.segments), SingleReport, limit)
