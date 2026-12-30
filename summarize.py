"""비교 결과 폴더를 표로 요약한다. 사용법: python summarize.py output/v4_final"""
import json
import statistics as st
import sys
from pathlib import Path

GROUPS = {"개발용 a~i": set("abcdefghi"), "검증용 j, k": set("jk")}
NAMES = {"team": "팀", "single": "단일 에이전트", "rule": "단순 규칙"}


def main(folder):
    rows = [json.loads(p.read_text(encoding="utf-8")) for p in Path(folder).glob("capture_*.json")]
    for group, letters in GROUPS.items():
        part = [r for r in rows if r["capture"][-1] in letters]
        if not part:
            continue
        print(f"\n### {group}\n\n| 방식 | 실행 | 찾은 병목 | 잘못 짚음 | CSV와 맞는 근거 | LLM이 멈춤을 먼저 둔 실행 | 평균 요금 | 평균 시간 | 평균 입력 토큰 |\n|---|---|---|---|---|---|---|---|---|")
        for kind, name in NAMES.items():
            rs = [r for r in part if r["kind"] == kind]
            # 예산을 넘은 구간이 없으면 LLM을 부르지 않으므로 요금과 시간 평균에서 뺀다
            ran = [r for r in rs if r["score"]["planted"]]
            if not ran:
                continue
            order = [r["llm_order_ok"] for r in rs if r.get("llm_order_ok") is not None]
            total = lambda k: sum(r["score"][k] for r in rs)
            print(f"| {name} | {len(rs)} | {total('found')}/{total('planted')} | {total('wrong')} | {total('evidence_ok')}/{total('evidence')} | {f'{sum(order)}/{len(order)}' if order else '-'} | "
                  f"${st.mean(r['cost'] for r in ran):.4f} | {st.mean(r['seconds'] for r in ran):.0f}초 | {st.mean(r['usage']['input'] for r in ran):,.0f} |")
    team = [r for r in rows if r["kind"] == "team"]
    print("\n다시 맡긴 과제:", sum(x["attempt"] > 1 for r in team for x in r["runs"]), "/ 과제", sum(len(r["tasks"]) for r in team),
          "· 워커 오류:", sum(bool(x["error"]) for r in team for x in r["runs"]))
    print("전체 요금: $%.3f" % sum(r["cost"] or 0 for r in rows))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1])
