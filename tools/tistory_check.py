"""Gate T: tistory.md must say the same facts as final.md in a different article.

Usage: python tools/tistory_check.py "output/[주제]"

Facts (nothing new may enter): every number, image and source link of tistory.md is in final.md.
Difference: another title, other headings, and few word sequences shared with final.md.
Whether a rewritten sentence kept its meaning is the fact-checker's job (티스토리 모드).
Prints JSON and exits 1 when something must change.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from post_stats import (BODY_MAX, SECTION_RE, body_lines, case_problems, cover_problems,  # noqa: E402
                        hashtag_problems, keyword_re, plain_text, relative_date_problems, source_problems,
                        summary_problems, title_line, unconfirmed_problems, voice_problems)

BODY_MIN = 1200  # catches a cut-off file. No new facts may enter, so a higher floor would force padding
SHINGLE = 3
SHARED_MAX = 0.35
IMAGES_MIN = 2
NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")
COUNT_RE = re.compile(r"(?<![\d.,])\d(?=\s?(?:가지|단계))")  # "2가지": counting, not a fact from a source
IMAGE_SRC_RE = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")
LINK_URL_RE = re.compile(r"\]\((https?://[^)\s]+)\)")
SKIP_RE = re.compile(r"^\s*(?:\||※|#|\[|문제 소지가|\*사진)")
LIST_NO_RE = re.compile(r"^\s*(?:▍\s*)?\d{1,2}\.\s+", re.M)


def numbers(text: str) -> set[str]:
    """Numbers written in the text, without addresses, image paths and list numbering."""
    cleaned = COUNT_RE.sub("", LIST_NO_RE.sub("", re.sub(r"\]\([^)]*\)", "]", text)))
    return {n.replace(",", "") for n in NUMBER_RE.findall(cleaned)}


def photo_credits(text: str) -> dict[str, str]:
    """Image path -> its `*사진: ...*` line, the credit that must travel with the picture."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return {m.group(1): after for line, after in zip(lines, lines[1:])
            if (m := IMAGE_SRC_RE.match(line)) and after.startswith("*사진")}


def prose(text: str) -> str:
    """Running text only: tables, closing notes, tags and link lines are the same on purpose."""
    return plain_text([line for line in body_lines(text) if line.strip() and not SKIP_RE.match(line)])


def shingles(text: str) -> list[tuple]:
    words = re.findall(r"[가-힣A-Za-z0-9.,%]+", prose(text))
    return [tuple(words[i:i + SHINGLE]) for i in range(len(words) - SHINGLE + 1)]


def shared_ratio(new: str, old: str) -> float:
    mine, known = shingles(new), set(shingles(old))
    return sum(s in known for s in mine) / len(mine) if mine else 0.0


def headings(text: str) -> list[str]:
    return [re.sub(r"^[#▍\s]*(?:\d+\.\s*)?", "", line).strip() for line in body_lines(text) if SECTION_RE.match(line)]


def check(new: str, old: str, main: str = "") -> dict:
    problems = []
    title, old_title = title_line(new).strip(), title_line(old).strip()
    if not title:
        problems.append("제목(# 줄)이 없다")
    elif title == old_title:
        problems.append("제목이 네이버 글과 같다")
    if main and not keyword_re(main).search(title):
        problems.append(f"제목에 메인 키워드 '{main}'가 없다")
    extra = sorted(numbers(new) - numbers(old))
    if extra:
        problems.append(f"final.md에 없는 숫자: {', '.join(extra[:10])}")
    images = IMAGE_SRC_RE.findall(new)
    unknown = [s for s in images if s not in IMAGE_SRC_RE.findall(old)]
    if unknown:
        problems.append(f"final.md에 없는 이미지: {', '.join(unknown)}")
    if len(images) < min(IMAGES_MIN, len(IMAGE_SRC_RE.findall(old))):
        problems.append(f"이미지 {len(images)}장 (기준 {IMAGES_MIN}장 이상)")
    credits = photo_credits(old)
    lost = [s for s in images if s in credits and photo_credits(new).get(s) != credits[s]]
    if lost:
        problems.append(f"사진 출처 캡션이 빠졌거나 다르다: {', '.join(lost)}")
    links = sorted(set(LINK_URL_RE.findall(new)) - set(LINK_URL_RE.findall(old)))
    if links:
        problems.append(f"final.md에 없는 링크: {', '.join(links)}")
    same_heads = [h for h in headings(new) if h in headings(old)]
    if same_heads:
        problems.append(f"네이버 글과 같은 소제목: {', '.join(same_heads)}")
    if not headings(new):
        problems.append("소제목(▍)이 없다")
    ratio = shared_ratio(new, old)
    if ratio > SHARED_MAX:
        problems.append(f"네이버 글과 겹치는 문장 흐름 {ratio:.0%} (기준 {SHARED_MAX:.0%} 이하)")
    chars = len(re.sub(r"\s", "", plain_text(body_lines(new))))
    if not BODY_MIN <= chars <= BODY_MAX:
        problems.append(f"본문 {chars}자 (기준 {BODY_MIN}~{BODY_MAX}자)")
    problems += (summary_problems(new) + source_problems(new) + hashtag_problems(new) + relative_date_problems(new)
                 + unconfirmed_problems(new) + case_problems(new, old) + voice_problems(new) + cover_problems(new))
    return {"ok": not problems, "title": title, "body_chars": chars, "shared": round(ratio, 2),
            "images": len(images), "problems": problems}


def main() -> int:
    if len(sys.argv) != 2:
        print('usage: python tools/tistory_check.py "output/[주제]"', file=sys.stderr)
        return 2
    folder = Path(sys.argv[1])
    try:
        new = (folder / "tistory.md").read_text(encoding="utf-8")
        old = (folder / "final.md").read_text(encoding="utf-8")
    except OSError as exc:
        print(f"cannot read: {exc}", file=sys.stderr)
        return 2
    try:
        keyword = json.loads((folder / "keywords.json").read_text(encoding="utf-8")).get("main", "")
    except (OSError, ValueError, AttributeError):
        keyword = ""
    report = check(new, old, keyword)
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
