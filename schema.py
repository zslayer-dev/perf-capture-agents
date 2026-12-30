"""에이전트가 주고받는 형식."""
from typing import Literal

from pydantic import BaseModel, Field

Cause = Literal["actor_tick", "animation", "physics", "garbage_collection", "loading",
                "draw_calls", "shadows_lights", "resolution_post", "unknown"]
CAUSE_KO = {
    "actor_tick": "액터 틱", "animation": "애니메이션", "physics": "물리",
    "garbage_collection": "가비지 컬렉션", "loading": "로딩", "draw_calls": "드로콜",
    "shadows_lights": "그림자와 조명", "resolution_post": "화면 해상도와 후처리", "unknown": "판단 불가",
}


class Evidence(BaseModel):
    column: str = Field(description="CSV 열 이름 그대로")
    segment: float = Field(description="도구가 돌려준 구간 값")
    baseline: float = Field(description="도구가 돌려준 평소 값")


class Finding(BaseModel):
    segment_id: str
    cause: Cause = Field(description="근거가 부족하면 unknown")
    explanation: str = Field(description="왜 이 원인으로 보는지 한두 문장")
    evidence: list[Evidence]
    next_check: str = Field(description="원인을 확정하려면 다음에 해 볼 일 한 문장")


class WorkerReport(BaseModel):
    findings: list[Finding]
    not_found: str = Field(description="알아내지 못한 점. 없으면 빈 문자열")


class Task(BaseModel):
    title: str
    segment_ids: list[str]
    instruction: str


class Plan(BaseModel):
    tasks: list[Task]


class Ticket(BaseModel):
    title: str = Field(description="할 일을 나타내는 짧은 제목")
    finding_ids: list[str] = Field(description="이 작업의 근거가 되는 분석 번호")
    why: str = Field(description="이 순위인 이유 한 문장")


class TicketList(BaseModel):
    tickets: list[Ticket] = Field(description="먼저 할 일부터 순서대로")


class SingleTicket(BaseModel):
    title: str = Field(description="할 일을 나타내는 짧은 제목")
    why: str = Field(description="이 순위인 이유 한 문장")
    findings: list[Finding]


class SingleReport(BaseModel):
    tickets: list[SingleTicket] = Field(description="먼저 할 일부터 순서대로")
