"""모델 설정과 사용량 계산."""
import os
from functools import lru_cache

from langchain_openai import ChatOpenAI

MODEL = os.environ.get("PERF_MODEL", "gpt-6-luna")
# 100만 토큰당 달러(입력, 캐시된 입력, 출력). 2026-12-30 공식 가격표 기준
PRICES = {"gpt-6-luna": (0.10, 0.01, 0.50)}


@lru_cache
def model():
    # 추론과 도구 호출을 함께 쓰려면 Responses API가 필요하다
    return ChatOpenAI(model=MODEL, use_responses_api=True, timeout=120, max_retries=2)


def usage_of(messages):
    total = {"input": 0, "cached": 0, "output": 0}
    for m in messages:
        u = getattr(m, "usage_metadata", None)
        if u:
            total["input"] += u["input_tokens"]
            total["cached"] += (u.get("input_token_details") or {}).get("cache_read", 0) or 0
            total["output"] += u["output_tokens"]
    return total


def add_usage(items):
    return {k: sum(i[k] for i in items) for k in ("input", "cached", "output")}


def cost(usage):
    if MODEL not in PRICES:
        return None
    fresh, cached, out = PRICES[MODEL]
    return ((usage["input"] - usage["cached"]) * fresh + usage["cached"] * cached + usage["output"] * out) / 1e6
