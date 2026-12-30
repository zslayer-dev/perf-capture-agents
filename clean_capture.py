"""캡처 CSV를 복사하면서 메타데이터 줄에서 허용한 항목만 남긴다(실행 명령, 로그인 ID 제거).
사용법: python clean_capture.py 원본.csv 사본.csv"""
import csv, sys

KEEP = {"[platform]", "[config]", "[engineversion]", "[cpu]", "[verbatimrhiname]",
        "[systemresolution.resx]", "[systemresolution.resy]"}
csv.field_size_limit(10**9)
with open(sys.argv[1], encoding="utf-8-sig", errors="replace", newline="") as f:
    lines = f.read().splitlines()
if not lines[-1].startswith("[HasHeaderRowAtEnd]"):
    sys.exit("메타데이터 줄을 찾지 못해 중단합니다")
meta = next(csv.reader([lines[-1]]))
kept = ["[HasHeaderRowAtEnd]", "1"]
for key, value in zip(meta, meta[1:]):
    if key.lower() in KEEP:
        kept += [key, value]
with open(sys.argv[2], "w", encoding="utf-8", newline="\n") as f:
    f.write("\n".join(lines[:-1]) + "\n" + ",".join(kept) + "\n")
