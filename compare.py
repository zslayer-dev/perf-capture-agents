"""팀, 단일 에이전트, 단순 규칙을 같은 캡처로 비교한다.
사용법: python compare.py [--repeat 2] [--only capture_b,capture_e]"""
import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

from baseline import run_rule, run_single
from graph import run_team
from perfdata import Capture
from review import check_evidence
from schema import Finding

HERE = Path(__file__).parent
TOLERANCE = 3


def truth(cap, answers, optional=False):
    """정답을 (구간, 원인) 쌍으로 바꾼다. 한 프레임짜리 정답은 순간 멈춤에만 맞춘다. 예산을 넘지 않는 병목은 찾을 대상이 아니다."""
    return {(s.id, a["cause"]) for a in answers if a.get("over_budget", True) and a.get("optional", False) == optional for s in cap.segments
            if (s.kind == "hitch") == (a["frames"][0] == a["frames"][1]) and s.first <= a["frames"][1] + TOLERANCE and s.last >= a["frames"][0] - TOLERANCE}


def score(cap, answers, result):
    want, either = truth(cap, answers), truth(cap, answers, optional=True)   # either: 채점하지 않는 항목. any는 그 구간 전체
    findings = [Finding(**{k: f[k] for k in Finding.model_fields}) for t in result["tickets"] for f in t["findings"]]
    got = {(f.segment_id, f.cause) for f in findings if f.cause != "unknown" and (f.segment_id, "any") not in either} - either
    checks = [ok for f in findings for ok, _ in check_evidence(cap, f)]
    return {"planted": len(want), "found": len(want & got), "wrong": len(got - want), "missed": sorted(want - got), "extra": sorted(got - want),
            "evidence_ok": sum(checks), "evidence": len(checks)}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--repeat", type=int, default=3)
    p.add_argument("--only", default="")
    a = p.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    answers = json.loads((HERE / "data/answers.json").read_text(encoding="utf-8"))
    out = HERE / "output" / datetime.now().strftime("%m%d_%H%M%S")
    out.mkdir(parents=True)
    paths = [p for p in sorted((HERE / "data").glob("capture_*.csv")) if not a.only or p.stem in a.only.split(",")]
    jobs = [(p, n) for n in range(1, a.repeat + 1) for p in paths]

    def job(item):
        path, n = item
        cap = Capture(path)
        team = run_team(path)
        # 단일 에이전트에는 팀이 실제로 쓴 만큼의 도구 호출 횟수를 준다
        results = [team, run_single(path, team["tool_calls"])] + ([run_rule(path)] if n == 1 else [])
        lines = []
        for r in results:
            r.update(capture=path.stem, repeat=n, score=score(cap, answers[path.name], r))
            (out / f"{path.stem}_{n}_{r['kind']}.json").write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
            s = r["score"]
            lines.append(f"{path.stem} #{n} {r['kind']:6} 찾음 {s['found']}/{s['planted']} 오답 {s['wrong']} 근거 {s['evidence_ok']}/{s['evidence']} "
                         f"도구 {r['tool_calls']} 토큰 {r['usage']['input']}/{r['usage']['output']} ${r['cost'] or 0:.4f} {r['seconds']:.0f}초 "
                         f"놓침 {s['missed']} 추가 {s['extra']}")
        return "\n".join(lines)

    with ThreadPoolExecutor(8) as pool:
        futures = {pool.submit(job, j): j for j in jobs}
        for f in as_completed(futures):
            path, n = futures[f]
            print(f.result() if not f.exception() else f"{path.stem} #{n} 실패: {f.exception()!r}"[:400], flush=True)
    print("저장:", out)


if __name__ == "__main__":
    main()
