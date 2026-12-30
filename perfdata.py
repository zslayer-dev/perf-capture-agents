"""캡처 CSV를 읽고, 예산을 넘은 구간과 통계를 계산한다. LLM을 쓰지 않는다."""
import csv
import math
import statistics
from dataclasses import dataclass

BUDGET_MS = 1000 / 60
HITCH_MS = 100      # 한 프레임이 이보다 길면 순간 멈춤으로 따로 다룬다
HITCH_LOOKBACK = 30 # 멈춤은 직전 이만큼의 프레임과 비교한다
MERGE_GAP = 5       # 이 프레임 수 이하로 끊긴 구간은 하나로 본다
SHORT_SEGMENT = 3   # 이보다 짧은 구간은 중앙값 대신 최댓값을 쓴다
SUMMARY = ("FrameTime", "GameThreadTime", "RenderThreadTime", "RHIThreadTime", "GPUTime")
# 프로파일러 자신의 비용은 게임의 병목이 아니므로 숨긴다
HIDDEN_PREFIXES = ("CsvProfiler/",)

csv.field_size_limit(10**9)


@dataclass(frozen=True)
class Segment:
    id: str
    first: int
    last: int
    kind: str = "slow"   # slow: 예산을 넘은 구간, hitch: 순간 멈춤

    @property
    def length(self):
        return self.last - self.first + 1


class Capture:
    def __init__(self, path):
        with open(path, encoding="utf-8-sig", errors="replace", newline="") as f:
            rows = [r for r in csv.reader(f) if r]
        if len(rows) < 2:
            raise ValueError("프레임 기록이 없습니다")
        # 캡처 도중 새 열이 생기면 마지막 머리글 줄에만 모두 들어 있다
        header_at_end = rows[-1][:2] == ["[HasHeaderRowAtEnd]", "1"]
        header = rows[-2] if header_at_end else rows[0]
        body = [r for r in rows[1:] if r[:3] != header[:3] and not r[0].startswith("[")]
        if "FrameTime" not in header:
            raise ValueError("FrameTime 열이 없습니다")
        if not body:
            raise ValueError("프레임 기록이 없습니다")
        at = header.index("FrameTime")
        if not all(at < len(r) and _is_number(r[at]) for r in body):   # 0ms로 읽으면 느린 구간이 없는 것처럼 보인다
            raise ValueError("FrameTime에 숫자가 아닌 값이 있습니다")
        self.events = []
        self.columns = {}
        for i, name in enumerate(header):
            cells = [r[i] if i < len(r) else "" for r in body]
            if name.upper() == "EVENTS":
                self.events = [(n, e) for n, cell in enumerate(cells) for e in cell.split(";") if e]
            elif name and not name.startswith(HIDDEN_PREFIXES):
                self.columns[name] = [_number(c) for c in cells]
        # FrameTime은 다른 열보다 한 프레임 늦게 기록된다(5.8.4에서 확인)
        frame = self.columns["FrameTime"]
        self.columns["FrameTime"] = frame[1:] + frame[-1:]
        self.frames = len(body)
        self.segments = self._find_segments()
        self._normal = [i for i, v in enumerate(self.columns["FrameTime"]) if v <= BUDGET_MS and i > 0]

    def _find_segments(self):
        """순간 멈춤(H)과 예산을 넘은 구간(S)을 따로 찾는다. 느린 구간 안에서 멈춘 프레임도 H로 나온다."""
        frame = self.columns["FrameTime"]
        hitches = _runs([i for i, v in enumerate(frame) if v > HITCH_MS], 1)
        slow = _runs([i for i, v in enumerate(frame) if BUDGET_MS < v <= HITCH_MS], MERGE_GAP)
        found = [Segment(f"H{n}", a, b, "hitch") for n, (a, b) in enumerate(hitches, 1)]
        found += [Segment(f"S{n}", a, b) for n, (a, b) in enumerate(slow, 1)]
        return sorted(found, key=lambda s: s.first)

    def segment(self, segment_id):
        return next((s for s in self.segments if s.id == segment_id), None)

    def value(self, column, segment):
        # 프레임 끝에서 멈추면 GameThreadTime과 개수 열은 다음 프레임에 기록되므로 멈춤은 한 프레임 더 본다
        last = segment.last + (segment.kind == "hitch")
        values = self.columns[column][segment.first:last + 1]
        return max(values) if segment.length <= SHORT_SEGMENT else statistics.median(values)

    def baseline(self, column, segment):
        """비교 기준. 느린 구간은 예산 안에 든 프레임, 멈춤은 바로 앞의 프레임들이다."""
        values = self.columns[column]
        if segment.kind == "hitch":
            frame = self.columns["FrameTime"]
            before = [values[i] for i in range(max(1, segment.first - HITCH_LOOKBACK), segment.first) if frame[i] <= HITCH_MS]
            if before:
                return statistics.median(before)
        return statistics.median(values[i] for i in self._normal) if self._normal else 0.0

    def stats(self, column, segment):
        return {"column": column, "segment": round(self.value(column, segment), 2), "baseline": round(self.baseline(column, segment), 2)}

    def summary(self, segment):
        return [self.stats(c, segment) for c in SUMMARY if c in self.columns]

    def top_changes(self, segment, kind="ms", limit=15):
        """평소보다 많이 늘어난 열. ms는 시간 열을 늘어난 양으로, count는 나머지 열을 늘어난 비율로 정렬한다."""
        found = []
        for name in self.columns:
            if is_time(name) != (kind == "ms"):
                continue
            s = self.stats(name, segment)
            delta = s["segment"] - s["baseline"]
            if delta > (0.1 if kind == "ms" else 0.5):
                found.append((delta if kind == "ms" else delta / (abs(s["baseline"]) + 1), s))
        return [s for _, s in sorted(found, key=lambda t: -t[0])[:limit]]

    def find_columns(self, word, limit=30):
        return [c for c in self.columns if word.lower() in c.lower()][:limit]

    def events_in(self, segment, margin=1):
        return [{"frame": n, "event": e} for n, e in self.events if segment.first - margin <= n <= segment.last + margin][:20]


def _runs(frames, gap):
    """gap프레임 안에서 이어지는 번호를 (처음, 끝)으로 묶는다."""
    out = []
    for i in frames:
        if out and i - out[-1][1] <= gap:
            out[-1][1] = i
        else:
            out.append([i, i])
    return out


def hitch_first(cap, tickets):
    """LLM이 정한 순서에서 멈춤 작업들이 모두 앞에 있는가. 멈춤이 없으면 None."""
    flags = [_worst_hitch(cap, t) > 0 for t in tickets]
    return flags == sorted(flags, reverse=True) if any(flags) else None


def order_tickets(cap, tickets):
    """멈춤 작업을 긴 것부터 맨 앞에 둔다. 나머지는 LLM이 정한 순서를 지킨다."""
    return sorted(tickets, key=lambda t: -_worst_hitch(cap, t))


def _worst_hitch(cap, ticket):
    segments = [cap.segment(f["segment_id"]) for f in ticket["findings"]]
    return max((cap.value("FrameTime", s) for s in segments if s and s.kind == "hitch"), default=0)


def _is_number(text):
    try:
        return math.isfinite(float(text))
    except ValueError:
        return False


def _number(text):
    try:
        return float(text)
    except ValueError:
        return 0.0


def is_time(name):
    leaf = name.split("/")[-1]
    return name.startswith(("Exclusive/", "GPU/", "RenderThreadIdle/")) or leaf.endswith(("Time", "TimeMs", "Ms", "_CriticalPath", "Delay"))


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    cap = Capture(sys.argv[1])
    print(f"프레임 {cap.frames}개, 열 {len(cap.columns)}개, 이벤트 {cap.events[:5]}")
    for seg in cap.segments:
        print(seg.id, seg.first, seg.last, {s["column"]: (s["baseline"], s["segment"]) for s in cap.summary(seg)})
        for kind in ("ms", "count"):
            print("   ", kind, [(s["column"], s["baseline"], s["segment"]) for s in cap.top_changes(seg, kind, 8)])
        if ev := cap.events_in(seg):
            print("    events", ev)
