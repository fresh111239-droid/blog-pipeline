"""Keep one day's posts from looking stamped from one mould (style-guide 6-3).

Usage: python tools/day_check.py "output/[날짜]/최우선 글감"

Run it twice: once when every keywords.json has its `form` (before the writers start) and once when
the posts are written. It checks that
  - every post has a form, and one form is used by at most 2 posts of the day
  - the same sentence does not appear in two posts (closing notes, AI notice, links and sources aside)
`outline` lists each post's title, first sentence and headings, to see at a glance whether the day's
posts open and unfold alike; the tool does not judge that.
Prints JSON and exits 1 when something must change.
"""
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from post_stats import FORMS, body_lines, plain_text  # noqa: E402

SAME_FORM_MAX = 2
SENTENCE_MIN = 20  # characters without spaces; shorter ones ("표로 보면 이렇다.") repeat naturally


def sentences(text: str) -> set[str]:
    lines = [line for line in body_lines(text)
             if line.strip() and not line.lstrip().startswith(("※", "|", "#", "[", "문제 소지가", "*사진"))]
    parts = re.split(r"(?<=[.?!])\s+|\n", plain_text(lines))
    return {p.strip() for p in parts if len(re.sub(r"\s", "", p)) >= SENTENCE_MIN}


def outline(text: str) -> str:
    """"title | first sentence | heading / heading" of one post."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    title = next((line[2:] for line in lines if line.startswith("# ")), "")
    intro = next((line for line in lines if not line.startswith(("#", "▍", "①", "!", "["))), "")
    first = re.split(r"(?<=[.?!])\s", plain_text([intro]).strip())[0]
    return " | ".join([title, first, " / ".join(line[1:].strip() for line in lines if line.startswith("▍"))])


def check(folder: Path) -> dict:
    posts = sorted(p.parent for p in folder.glob("*/keywords.json"))
    problems, forms, seen, outlines = [], defaultdict(list), defaultdict(list), []
    if not posts:
        problems.append(f"keywords.json이 있는 글이 없다: {folder}")
    for post in posts:
        try:
            form = json.loads((post / "keywords.json").read_text(encoding="utf-8")).get("form")
        except (OSError, ValueError, AttributeError) as exc:
            problems.append(f"{post.name}: keywords.json을 읽지 못했다 ({exc})")
            continue
        if form not in FORMS:
            problems.append(f"{post.name}: 글 틀(form)이 없다. {'·'.join(FORMS)} 중 하나를 적는다")
        else:
            forms[form].append(post.name)
        text_file = next((post / n for n in ("final.md", "draft.md") if (post / n).is_file()), None)
        if text_file:
            text = text_file.read_text(encoding="utf-8")
            outlines.append(outline(text))
            for sentence in sentences(text):
                seen[sentence].append(post.name)
    for form, names in forms.items():
        if len(names) > SAME_FORM_MAX:
            problems.append(f"{form} {len(names)}개 (하루 {SAME_FORM_MAX}개 이하): {', '.join(names)}")
    problems += [f"같은 문장이 {len(names)}개 글에 있다: {s[:40]} ({', '.join(names)})"
                 for s, names in seen.items() if len(names) > 1]
    return {"ok": not problems, "posts": len(posts), "forms": {k: len(v) for k, v in forms.items()},
            "problems": problems, "outline": outlines}


def main() -> int:
    if len(sys.argv) != 2:
        print('usage: python tools/day_check.py "output/[날짜]/최우선 글감"', file=sys.stderr)
        return 2
    sys.stdout.reconfigure(encoding="utf-8")
    report = check(Path(sys.argv[1]))
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
