# 성능 캡처 분석 팀

언리얼 엔진 CSV 프로파일러 캡처를 넣으면 60fps 예산을 넘은 구간과 순간 멈춤을 찾고, 여러 워커가 구간별 원인 후보를 동시에 분석해 최적화 작업 목록을 만듭니다. LangGraph로 만든 오케스트레이터-워커 예제입니다.

![데모 화면](docs/demo.png)

- 구간 찾기, 수치 계산, 점검은 코드가 하고 LLM은 원인 해석과 정리만 합니다.
- 설계는 [DESIGN.md](DESIGN.md), 비교 결과와 회고는 [REPORT.md](REPORT.md)에 있습니다.

## 실행

Python 3.12에서 확인했습니다. OpenAI API 키가 필요합니다.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
$env:OPENAI_API_KEY = "발급받은 키"
.venv\Scripts\python -m streamlit run app.py
```

키가 없어도 화면의 "저장된 실행 결과 보기"와 아래 시험은 동작합니다.

| 할 일 | 명령(가상환경의 python) | LLM 호출 |
|---|---|---|
| 시험 | `python -m pytest -q` | 없음 |
| 캡처 하나 살펴보기 | `python perfdata.py data/capture_g.csv` | 없음 |
| 전체 비교 | `python compare.py --repeat 3` | 있음(약 $0.20) |
| 비교 결과 요약 | `python summarize.py output/v4_final` | 없음 |

## 파일

| 파일 | 역할 |
|---|---|
| `perfdata.py` | CSV 읽기, 예산 초과 구간과 통계 |
| `tools.py` | 에이전트가 캡처를 조회하는 도구 |
| `agents.py`, `graph.py` | 기획, 워커, 종합과 LangGraph 흐름 |
| `review.py` | 근거 수치와 원인을 코드로 점검 |
| `baseline.py`, `compare.py` | 단일 에이전트, 단순 규칙, 비교 |
| `data/` | 캡처 11개와 채점용 정답 |
| `unreal/` | 병목을 심은 언리얼 5.8 프로젝트와 캡처 스크립트 |

## AI와 함께 만든 과정

Claude Code와 대화하며 만들었습니다.

| 누가 | 한 일 |
|---|---|
| 사람 | 주제 선택, 결과 읽기, 단일 에이전트가 낫다는 판단과 이유, 순간 멈춤을 1순위로 올리라는 결정, 고친 뒤 다시 비교하라는 결정 |
| AI | 주제 후보와 설계 제안, 코드와 언리얼 프로젝트 작성, 캡처와 비교 실행, 문서 초안 작성 |

AI가 만든 첫 결과를 그대로 쓰지 않고 고친 내용은 [REPORT.md](REPORT.md) 4절의 "결과물을 읽고 내린 판단"과 5절에 있습니다. 고치기 전후의 실행 기록은 `output/`의 `v1_before_fix`부터 `v4_final`까지 남겼습니다.

## 알아 둘 점

내 캡처를 공개하기 전에는 `python clean_capture.py 원본.csv 사본.csv`로 실행 명령과 로그인 ID를 지우세요.
언리얼 프로젝트는 한글이 없는 경로에 두어야 빌드됩니다.
