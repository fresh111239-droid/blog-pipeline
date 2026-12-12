"""Measure a draft against style-guide 7-4 and 9-3.

Usage: python tools/post_stats.py output/.../draft.md
Body = lines after the title up to the "참고 출처" line, image lines removed.
Checks body length (BODY_MIN..BODY_MAX), bold and ==highlight== usage, section count,
image count, that every "참고 출처" item carries a markdown link to the original,
that the hashtag line has HASHTAG_COUNT tags that all appear in the title or body
(spaces ignored), and that no relative date ("어제", "이번 주", "올해") is used
(style-guide 0·5장).
Prints one JSON object and exits 1 when a limit is broken, so the
orchestrator can use it at gate F. A short body is fixed by adding
research.md content, never by padding (style-guide 7-4).
"""
import json
import re
import sys
from pathlib import Path

BODY_MIN = 3000  # 2026-12-12 사용자 결정: 본문 3,000자 이상
BODY_MAX = 4000  # 상한은 사용자 지정 없음. 늘려 쓰기를 막는 장치로 둔다
IMAGES_MAX = 10
BOLD_MAX = 8
BOLD_SPAN_MAX = 30
HL_MAX = 4
HL_SPAN_MAX = 60
SECTIONS_MIN = 3
SECTIONS_MAX = 4

SOURCES_RE = re.compile(r"^\W*(?:#+\s*)?(?:\*\*)?참고 출처")
SOURCE_ITEM_RE = re.compile(r"^\s*[-*]\s+\S")
LINK_RE = re.compile(r"\[[^\]]+\]\(https?://[^)\s]+\)")
IMAGE_RE = re.compile(r"^\s*(?:!\[.*?\]\(.*?\)|\[IMAGE\s*:.*\])\s*$")
SECTION_RE = re.compile(r"^(?:#{2,3}\s|▍)")
BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
HL_RE = re.compile(r"==(.+?)==")
HASHTAG_COUNT = 10
HASHTAG_LINE_RE = re.compile(r"^#[^\s#]+(?:\s+#[^\s#]+)*\s*$")
# Relative dates change meaning after publishing. "내일배움카드" is a programme name.
RELATIVE_DATE_RE = re.compile(
    r"(?<![가-힣])(?:오늘|어제|그저께|그제|내일(?!배움)|모레|금주|올해|작년|내년|지난해"
    r"|(?:이번|지난|다음)\s?(?:주|달)|지난\s\d{1,2}일)")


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


def image_count(text: str) -> int:
    """Count body image lines (![..](..) or [IMAGE : ..]) between the title and 참고 출처."""
    lines = text.splitlines()
    start = next((i + 1 for i, line in enumerate(lines) if line.startswith("# ")), 0)
    count = 0
    for line in lines[start:]:
        if SOURCES_RE.match(line):
            break
        if IMAGE_RE.match(line):
            count += 1
    return count


def title_line(text: str) -> str:
    return next((line[2:] for line in text.splitlines() if line.startswith("# ")), "")


def plain_text(lines: list[str]) -> str:
    return HL_RE.sub(r"\1", BOLD_RE.sub(r"\1", "\n".join(lines)))


def hashtags(text: str) -> list[str]:
    """Words of the last hashtag line ("#a #b ..."), without the '#'."""
    tag_lines = [line for line in text.splitlines() if HASHTAG_LINE_RE.match(line.strip())]
    return [t.lstrip("#") for t in tag_lines[-1].split()] if tag_lines else []


def squash(text: str) -> str:
    """Lowercase and drop spaces and joiners, so "GMR-001" matches #GMR001."""
    return re.sub(r"[\s\-·.,/]", "", text).lower()


def tag_in_text(tag: str, squashed: str) -> bool:
    """A tag counts if it is in the text, or is two body words joined (#비트코인전망)."""
    if tag in squashed:
        return True
    return any(tag[:i] in squashed and tag[i:] in squashed for i in range(2, len(tag) - 1))


def hashtag_problems(text: str) -> list[str]:
    tags = hashtags(text)
    if len(tags) != HASHTAG_COUNT:
        return [f"해시태그 {len(tags)}개 (기준 {HASHTAG_COUNT}개, 마지막 줄에 #단어 형식)"]
    squashed = squash(plain_text([title_line(text)] + body_lines(text)))
    missing = [t for t in tags if not tag_in_text(squash(t), squashed)]
    if missing:
        return [f"본문에 없는 해시태그 {len(missing)}개: {', '.join(missing)}"]
    return []


def relative_date_problems(text: str) -> list[str]:
    found = RELATIVE_DATE_RE.findall(plain_text([title_line(text)] + body_lines(text)))
    if not found:
        return []
    shown = ", ".join(f"'{w}'" for w in dict.fromkeys(found))
    return [f"상대 날짜 {len(found)}개: {shown} (절대 날짜로 쓴다)"]


def source_items(text: str) -> list[str] | None:
    """Return the list items under "참고 출처", or None if the section is missing."""
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if SOURCES_RE.match(line)), None)
    if start is None:
        return None
    return [line for line in lines[start + 1:] if SOURCE_ITEM_RE.match(line)]


def source_problems(text: str) -> list[str]:
    items = source_items(text)
    if items is None or not items:
        return ["참고 출처 목록이 없다"]
    unlinked = [line for line in items if not LINK_RE.search(line)]
    if unlinked:
        return [f"원문 링크 없는 참고 출처 {len(unlinked)}개 ([자료명](https://...) 형식)"]
    return []


def stats(text: str) -> dict:
    body = body_lines(text)
    plain = [line for line in body if not SECTION_RE.match(line)]
    bolds = [m for line in plain for m in BOLD_RE.findall(line)]
    highlights = [m for line in plain for m in HL_RE.findall(line)]
    chars = len(re.sub(r"\s", "", HL_RE.sub(r"\1", BOLD_RE.sub(r"\1", "\n".join(body)))))
    sections = sum(1 for line in body if SECTION_RE.match(line))
    problems = []
    notes = []
    if chars > BODY_MAX:
        problems.append(f"본문 {chars}자 (기준 {BODY_MAX}자 이하)")
    elif chars < BODY_MIN:
        problems.append(f"본문 {chars}자 (기준 {BODY_MIN}자 이상, research.md 내용으로 보충)")
    if len(bolds) > BOLD_MAX:
        problems.append(f"굵게 {len(bolds)}개 (기준 {BOLD_MAX}개 이하)")
    long_bolds = [b for b in bolds if len(b) > BOLD_SPAN_MAX]
    if long_bolds:
        problems.append(f"30자 넘는 굵게 {len(long_bolds)}개")
    if len(highlights) > HL_MAX:
        problems.append(f"형광펜 {len(highlights)}개 (기준 {HL_MAX}개 이하)")
    long_hl = [h for h in highlights if len(h) > HL_SPAN_MAX]
    if long_hl:
        problems.append(f"형광펜 {HL_SPAN_MAX}자 넘는 문장 {len(long_hl)}개")
    if not SECTIONS_MIN <= sections <= SECTIONS_MAX:
        problems.append(f"소제목 {sections}개 (기준 {SECTIONS_MIN}~{SECTIONS_MAX}개)")
    images = image_count(text)
    if images > IMAGES_MAX:
        problems.append(f"본문 이미지 {images}장 (기준 {IMAGES_MAX}장 이하)")
    problems += source_problems(text)
    problems += hashtag_problems(text)
    problems += relative_date_problems(text)
    return {"images": images, "hashtags": len(hashtags(text)), "body_chars": chars, "bold_count": len(bolds), "highlight_count": len(highlights), "sections": sections,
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
