"""데모 화면. 실행: streamlit run app.py"""
import json
import os
import tempfile
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from graph import run_team
from perfdata import BUDGET_MS, HITCH_MS, Capture
from schema import CAUSE_KO

HERE = Path(__file__).parent
BLUE, ORANGE = "#257de0", "#f47230"
st.set_page_config(page_title="성능 캡처 분석 팀", layout="wide")


@st.cache_data
def frame_table(path, stamp):
    cap = Capture(path)
    names = {"GameThreadTime": "게임 스레드", "GPUTime": "GPU"}
    # 1,200프레임을 그대로 그리면 겹치므로 10프레임마다 가장 큰 값을 쓴다
    rows = [{"프레임": i, "영역": ko, "ms": max(cap.columns[c][i:i + 10])} for c, ko in names.items() for i in range(0, cap.frames, 10)]
    return pd.DataFrame(rows), [vars(s) for s in cap.segments]


def show_chart(path):
    table, segments = frame_table(str(path), os.path.getmtime(path))
    # 순간 멈춤 하나 때문에 나머지가 납작해지지 않도록 세로축을 60ms에서 자른다
    table = table.assign(그린값=table["ms"].clip(upper=60))
    lines = alt.Chart(table).mark_line().encode(
        x=alt.X("프레임:Q", title="프레임"), y=alt.Y("그린값:Q", title="ms (60 이상은 잘라 표시)", scale=alt.Scale(domain=[0, 60])),
        color=alt.Color("영역:N", scale=alt.Scale(domain=["게임 스레드", "GPU"], range=[BLUE, ORANGE]), legend=alt.Legend(orient="top", title=None)),
        strokeDash=alt.StrokeDash("영역:N", scale=alt.Scale(domain=["게임 스레드", "GPU"], range=[[1, 0], [3, 2]]), legend=None),
        tooltip=["프레임", "영역", alt.Tooltip("ms:Q", format=".1f")])
    budget = alt.Chart(pd.DataFrame({"y": [BUDGET_MS]})).mark_rule(strokeDash=[6, 4], color="gray").encode(y="y:Q")
    layers = [lines, budget]
    if segments:
        seg = pd.DataFrame(segments).assign(end=lambda d: d["last"] + 8)
        layers.insert(0, alt.Chart(seg).mark_rect(opacity=0.12, color="gray").encode(x=alt.X("first:Q", title="프레임"), x2="end:Q"))
        # 멈춤은 느린 구간과 자리가 겹치므로 이름을 한 줄 아래에 쓴다
        for kind, y in (("slow", 12), ("hitch", 26)):
            layers.append(alt.Chart(seg[seg["kind"] == kind]).mark_text(align="left", dx=3, dy=-4, color="gray").encode(
                x=alt.X("first:Q", title="프레임"), y=alt.value(y), text="id:N"))
    st.altair_chart(alt.layer(*layers).properties(height=240), width="stretch")
    st.caption(f"점선은 60fps 예산 {BUDGET_MS:.1f}ms, 회색 칸 중 S는 예산을 넘은 구간, H는 {HITCH_MS}ms를 넘은 순간 멈춤입니다.")


def show_finding(f):
    st.markdown(f"**{f['segment_id']} · {CAUSE_KO[f['cause']]}** — {f['explanation']}")
    if f["evidence"]:
        st.dataframe(pd.DataFrame(f["evidence"]).rename(columns={"column": "근거 열", "baseline": "평소", "segment": "구간"})[["근거 열", "평소", "구간"]],
                     hide_index=True, width="stretch")


def show_result(r):
    st.subheader("최적화 작업 목록")
    if not r["segments"]:
        st.success("예산을 넘은 구간이 없습니다. 워커를 부르지 않고 끝냈습니다.")
        return
    done = {f["segment_id"] for t in r["tickets"] for f in t["findings"]}
    left = [s["id"] for s in r["segments"] if s["id"] not in done]
    if not r["tickets"]:
        st.error(f"분석하지 못했습니다. 예산을 넘은 구간이 {len(left)}개 있지만({', '.join(left)}) 워커가 결과를 내지 못했습니다. 이유는 아래 실행 기록에 있습니다.")
    elif left:
        st.warning(f"분석하지 못한 구간: {', '.join(left)}. 아래 작업 목록에는 이 구간의 원인이 없습니다. 이유는 실행 기록에 있습니다.")
    for n, t in enumerate(r["tickets"], 1):
        with st.container(border=True):
            st.markdown(f"#### {n}. {t['title']}")
            st.write(t["why"])
            for f in t["findings"]:
                bad = f["status"] != "점검 통과"
                st.markdown(f"- {f['segment_id']} · 원인 후보: **{CAUSE_KO[f['cause']]}** · {f['status']}")
                for p in f["problems"] if bad else []:
                    st.caption(f"점검에서 걸린 이유: {p}")
                st.caption(f"다음 확인: {f['next_check']}")

    st.subheader("실행 기록")
    a, b, c, d = st.columns(4)
    a.metric("과제", len(r["tasks"]))
    b.metric("다시 맡긴 일", sum(x["attempt"] > 1 for x in r["runs"]))
    c.metric("도구 호출", r["tool_calls"])
    d.metric("요금", f"${r['cost']:.4f}" if r["cost"] is not None else "단가 없음")
    bars = [{"이름": {"plan": "기획", "synthesize": "종합"}[x["step"]], "시작": x["start"], "끝": x["end"], "역할": "코디네이터"} for x in r["calls"]]
    bars += [{"이름": f"워커 {x['task_id']}" + (" 다시" if x["attempt"] > 1 else ""), "시작": x["start"], "끝": x["end"], "역할": "워커"} for x in r["runs"]]
    order = [x["이름"] for x in sorted(bars, key=lambda x: (x["시작"], x["이름"]))]
    st.altair_chart(alt.Chart(pd.DataFrame(bars)).mark_bar(cornerRadius=3).encode(
        x=alt.X("시작:Q", title="시작한 뒤 지난 시간(초)"), x2="끝:Q", y=alt.Y("이름:N", sort=order, title=None, axis=alt.Axis(labelOverlap=False)),
        color=alt.Color("역할:N", scale=alt.Scale(domain=["코디네이터", "워커"], range=[ORANGE, BLUE]), legend=alt.Legend(orient="top", title=None)),
        tooltip=["이름", alt.Tooltip("시작:Q", format=".1f"), alt.Tooltip("끝:Q", format=".1f")]).properties(height=36 * len(bars) + 40), width="stretch")

    st.subheader("워커마다 받은 일과 돌려준 결과")
    reviews = {(x["task_id"], x["attempt"]): x["problems"] for x in r["reviews"]}
    for t in r["tasks"]:
        for x in sorted((x for x in r["runs"] if x["task_id"] == t["id"]), key=lambda x: x["attempt"]):
            again = " (다시 맡김)" if x["attempt"] > 1 else ""
            with st.expander(f"{t['id']}{again} · {t['title']} · 구간 {', '.join(t['segment_ids'])}", expanded=t is r["tasks"][0]):
                st.markdown(f"**받은 지시**: {t['instruction']}")
                for p in x["feedback"]:
                    st.caption(f"함께 전달한 점검 의견: {p}")
                if x["error"]:
                    st.error(x["error"])
                for f in x["findings"]:
                    show_finding(f)
                if x["not_found"]:
                    st.markdown(f"**알아내지 못한 점**: {x['not_found']}")
                problems = reviews.get((x["task_id"], x["attempt"]), [])
                st.caption("점검: " + ("통과" if not problems else " / ".join(problems)))
                st.caption(f"도구 {x['tool_calls']}번 · 입력 {x['usage']['input']:,} / 출력 {x['usage']['output']:,} 토큰 · {x['end'] - x['start']:.1f}초")


st.title("성능 캡처 분석 팀")
st.write("언리얼 CSV 프로파일러 캡처에서 예산을 넘은 구간을 찾아, 원인 후보와 최적화 작업 목록을 만듭니다.")
samples = {p.stem: p for p in sorted((HERE / "data").glob("capture_*.csv"))}
left, right = st.columns(2)
wanted = st.query_params.get("capture", "capture_g")
name = left.selectbox("예시 캡처", list(samples), index=list(samples).index(wanted) if wanted in samples else 0)
upload = right.file_uploader("또는 내 CSV 올리기", type="csv")
path, key = samples[name], name
if upload:
    key = f"upload-{upload.file_id}"
    path = Path(tempfile.gettempdir()) / f"perf_{upload.file_id}.csv"
    path.write_bytes(upload.getvalue())
try:
    show_chart(path)
except Exception as e:
    st.error(f"언리얼 CSV 프로파일러 파일로 읽지 못했습니다: {e if isinstance(e, ValueError) else type(e).__name__}")
    st.stop()

results = st.session_state.setdefault("results", {})
saved = HERE / "output/v4_final" / f"{key}_1_team.json"
run, load = st.columns([1, 3])
if run.button("분석 실행", type="primary"):
    if not os.environ.get("OPENAI_API_KEY"):
        st.error("OPENAI_API_KEY 환경 변수가 없습니다. README의 실행 방법을 확인하세요.")
    else:
        with st.spinner("워커들이 구간을 동시에 분석하고 있습니다. 보통 15~50초 걸립니다."):
            try:
                results[key] = ("방금 실행한 결과입니다.", run_team(path))
            except Exception as e:
                st.error(f"실행하지 못했습니다: {type(e).__name__}: {e}"[:300])
if saved.exists() and (load.button("저장된 실행 결과 보기") or (st.query_params.get("saved") and key not in results)):
    results[key] = ("비교 실험 때 저장한 결과입니다. LLM을 부르지 않았습니다.", json.loads(saved.read_text(encoding="utf-8")))
if key in results:
    note, result = results[key]
    st.info(note)
    show_result(result)
