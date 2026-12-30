"""에이전트가 캡처를 조회하는 도구. 팀과 단일 에이전트가 똑같이 쓴다."""
import json
from typing import Literal

from langchain_core.tools import ToolException, tool

from perfdata import Capture


def make_tools(cap: Capture):
    def lookup(segment_id):
        seg = cap.segment(segment_id)
        if seg is None:
            raise ToolException(f"없는 구간: {segment_id}. 있는 구간: {[s.id for s in cap.segments]}")
        return seg

    def reply(value):
        return json.dumps(value, ensure_ascii=False)

    @tool
    def top_changes(segment_id: str, kind: Literal["ms", "count"]) -> str:
        """구간에서 평소보다 많이 늘어난 열을 돌려준다. kind가 ms면 시간, count면 개수와 메모리."""
        return reply(cap.top_changes(lookup(segment_id), kind))

    @tool
    def column_stats(segment_id: str, columns: list[str]) -> str:
        """이름을 준 열(최대 10개)의 구간 값과 평소 값을 돌려준다."""
        seg = lookup(segment_id)
        return reply([cap.stats(c, seg) if c in cap.columns else {"column": c, "error": "없는 열"} for c in columns[:10]])

    @tool
    def find_columns(word: str) -> str:
        """이름에 단어가 들어간 열을 찾는다. 예: Shadow, Tick, GC"""
        return reply(cap.find_columns(word))

    @tool
    def events(segment_id: str) -> str:
        """구간에서 기록된 이벤트를 돌려준다."""
        return reply(cap.events_in(lookup(segment_id)))

    tools = [top_changes, column_stats, find_columns, events]
    for t in tools:
        t.handle_tool_error = True
    return tools
