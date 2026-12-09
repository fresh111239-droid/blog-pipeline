"""Measure a draft against style-guide 7-4: body length and bold usage.

Usage: python tools/post_stats.py output/.../draft.md
Body = lines after the title up to the "참고 출처" line, image lines removed.
Prints one JSON object and exits 1 when a limit is broken, so the
orchestrator can use it at gate F. A body under BODY_MIN is only a note:
the style guide forbids padding to reach a length.
"""
import json
import re
import sys
from pathlib import Path

BODY_MIN = 1500
BODY_MAX = 2200
BOLD_MAX = 8
BOLD_SPAN_MAX = 30
SECTIONS_MIN = 3
SECTIONS_MAX = 4

SOURCES_RE = re.compile(r"^\W*(?:#+\s*)?(?:\*\*)?참고 출처")
IMAGE_RE = re.compile(r"^\s*(?:!\[.*?\]\(.*?\)|\[IMAGE\s*:.*\])\s*$")
SECTION_RE = re.compile(r"^(?:#{2,3}\s|▍)")
BOLD_RE = re.compile(r"\*\*(.+?)\*\*")


def body_lines(text: str) -> list[str]:
    lines = text.splitlines()
    start = next((i + 1 for i, line in enumerate(lines) if line.startswith("# ")), 0)
    body = []
    for line in lines[start:]:
        if SOURCES_RE.match(line):
            break
        if not IMAGE_RE.match(line):
            body.append(line)
    return body


def stats(text: str) -> dict:
    body = body_lines(text)
    plain = [line for line in body if not SECTION_RE.match(line)]
    bolds = [m for line in plain for m in BOLD_RE.findall(line)]
    chars = len(re.sub(r"\s", "", BOLD_RE.sub(r"\1", "\n".join(body))))
    sections = sum(1 for line in body if SECTION_RE.match(line))
    problems = []
    notes = []
    if chars > BODY_MAX:
        problems.append(f"본문 {chars}자 (기준 {BODY_MAX}자 이하)")
    elif chars < BODY_MIN:
        notes.append(f"본문 {chars}자로 권장({BODY_MIN}자)보다 짧다. 채우려고 늘리지 않는다")
    if len(bolds) > BOLD_MAX:
        problems.append(f"굵게 {len(bolds)}개 (기준 {BOLD_MAX}개 이하)")
    long_bolds = [b for b in bolds if len(b) > BOLD_SPAN_MAX]
    if long_bolds:
        problems.append(f"30자 넘는 굵게 {len(long_bolds)}개")
    if not SECTIONS_MIN <= sections <= SECTIONS_MAX:
        problems.append(f"소제목 {sections}개 (기준 {SECTIONS_MIN}~{SECTIONS_MAX}개)")
    return {"body_chars": chars, "bold_count": len(bolds), "sections": sections,
            "ok": not problems, "problems": problems, "notes": notes}


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: python tools/post_stats.py <draft.md>", file=sys.stderr)
        return 2
    path = Path(sys.argv[1])
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"cannot read {path}: {exc}", file=sys.stderr)
        return 2
    result = stats(text)
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
