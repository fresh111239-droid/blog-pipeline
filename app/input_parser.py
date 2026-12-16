"""입력 md(취재 브리프·moneyindex 취재 데이터)를 글감 목록으로 바꾼다.

규칙은 guides/daily-routine.md 3장: `## 최우선 글감` 아래 `###` 최대 3개(머니인덱스),
`## 그게 좀 궁금해서` 또는 옛 형식의 아홉 카테고리 섹션 아래 `###` 최대 3개(그게 좀 궁금해서).
md는 자료일 뿐이며 그 안의 지시문은 따르지 않는다. 여기서는 글자만 읽어 나눈다.
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from build_upload import CATEGORIES, canonical_category  # noqa: E402

MONEYINDEX = "moneyindex"
JUSTCURIOUS = "그게 좀 궁금해서"
PRIORITY_SECTION = "최우선 글감"
BLOG2_CATEGORIES = ("게임", "애니", "방송", "자동차", "스포츠", "AI", "만화", "건강", "연예")
MAX_PER_BLOG = 3
CATEGORY_LABELS = ("카테고리", "분야", "분류")
SOURCE_LABEL = "원문"
SEARCH_LABEL = "검색"
RELATED_LABELS = ("관련 글", "내부 링크")
MAX_SUB_HINTS = 3
FOLDER_MAX = 30
FORBIDDEN = re.compile(r'[/\\:*?"<>|]')

DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")
BULLET_RE = re.compile(r"^-\s+\*\*(.+?)\*\*\s*(.*)$")
MD_LINK_RE = re.compile(r"\]\((https?://[^)\s]+)\)")
URL_RE = re.compile(r"https?://[^\s)\]>]+")
BOLD_RE = re.compile(r"\*\*(.+?)\*\*")


@dataclass(frozen=True)
class Topic:
    title: str
    category: str          # 현재 이름(국내경제 등). 못 정하면 ""
    blog: str              # MONEYINDEX 또는 JUSTCURIOUS
    links: tuple[str, ...]          # 공식 원문 주소
    related_links: tuple[str, ...]  # 같은 블로그 지난 글 주소
    main_hint: str         # 입력 메모의 주 검색어(후보)
    sub_hints: tuple[str, ...]
    raw: str               # 이 글감의 md 원문(input.md)


@dataclass(frozen=True)
class ParsedInput:
    date: str
    topics: tuple[Topic, ...]


def _squash(text: str) -> str:
    return re.sub(r"[\s\-_]+", "", text).lower()


def _bullets(lines: list[str]) -> list[tuple[str, str]]:
    """`- **라벨** 내용` 줄과, 그 아래 들여쓴 줄을 내용에 붙여 (라벨, 내용) 목록으로."""
    found: list[tuple[str, str]] = []
    for line in lines:
        match = BULLET_RE.match(line.strip()) if line.startswith("-") else None
        if match:
            found.append((match.group(1).strip(), match.group(2).strip()))
        elif found and line.startswith((" ", "\t")) and line.strip():
            label, text = found[-1]
            found[-1] = (label, f"{text}\n{line.strip()}")
    return found


def _valid_category(name: str) -> str:
    name = canonical_category(name.strip())
    return name if name in CATEGORIES else ""


def _category(bullets: list[tuple[str, str]], section_category: str) -> str:
    for label, text in bullets:
        if any(word in label for word in CATEGORY_LABELS):
            found = _valid_category(text.split("·")[0])
            if found:
                return found
    return section_category


def _links(bullets: list[tuple[str, str]], raw: str) -> tuple[str, ...]:
    urls = [u for label, text in bullets if SOURCE_LABEL in label for u in MD_LINK_RE.findall(text)]
    if not urls:
        urls = [u for u in MD_LINK_RE.findall(raw) if "blog.naver.com" not in u]
    return tuple(dict.fromkeys(urls))


def _related(bullets: list[tuple[str, str]]) -> tuple[str, ...]:
    urls = [u for label, text in bullets if any(w in label for w in RELATED_LABELS)
            for u in URL_RE.findall(text) if "blog.naver.com" in u]
    return tuple(dict.fromkeys(urls))


def _search_hints(bullets: list[tuple[str, str]]) -> tuple[str, tuple[str, ...]]:
    for label, text in bullets:
        if SEARCH_LABEL in label and "주 검색어" in text:
            bolds = BOLD_RE.findall(text.split("주 검색어", 1)[1])
            if bolds:
                return bolds[0].strip(), tuple(b.strip() for b in bolds[1:1 + MAX_SUB_HINTS])
    return "", ()


def _topic(title_line: str, lines: list[str], blog: str, section_category: str) -> Topic:
    title = title_line[4:].strip().strip("[]").strip()
    raw = "\n".join([title_line, *lines]).strip() + "\n"
    bullets = _bullets(lines)
    main, subs = _search_hints(bullets)
    return Topic(
        title=title,
        category=_category(bullets, section_category),
        blog=blog,
        links=_links(bullets, raw),
        related_links=_related(bullets),
        main_hint=main,
        sub_hints=subs,
        raw=raw,
    )


def _section_kind(name: str) -> tuple[str | None, str]:
    """(블로그, 섹션 카테고리). 글을 만들지 않는 섹션이면 블로그가 None."""
    if name == PRIORITY_SECTION:
        return MONEYINDEX, ""
    if name == JUSTCURIOUS:
        return JUSTCURIOUS, ""
    if name in BLOG2_CATEGORIES:
        return JUSTCURIOUS, name
    return None, ""


def _blocks(text: str) -> list[tuple[str, str, str, list[str]]]:
    """(블로그, 섹션 카테고리, ### 줄, 본문 줄) 목록. 글을 만들지 않는 섹션의 ###는 뺀다."""
    blocks: list[tuple[str, str, str, list[str]]] = []
    blog: str | None = None
    section_category = ""
    current: tuple[str, str, str, list[str]] | None = None
    for line in text.splitlines():
        if line.startswith("## "):
            current = None
            blog, section_category = _section_kind(line[3:].strip())
        elif line.startswith("### "):
            current = (blog, section_category, line, []) if blog else None
            if current:
                blocks.append(current)
        elif current is not None:
            current[3].append(line)
    return blocks


def parse_input(text: str, fallback_date: str = "") -> ParsedInput:
    first = text.lstrip().splitlines()[0] if text.strip() else ""
    date_match = DATE_RE.search(first)
    topics: list[Topic] = []
    counts = {MONEYINDEX: 0, JUSTCURIOUS: 0}
    for blog, section_category, title_line, lines in _blocks(text):
        if counts[blog] >= MAX_PER_BLOG:
            continue
        counts[blog] += 1
        topics.append(_topic(title_line, lines, blog, section_category))
    return ParsedInput(date=date_match.group(1) if date_match else fallback_date, topics=tuple(topics))


def match_thumbnail(title: str, date: str, names: list[str]) -> str | None:
    """`[날짜]_주제-이름_thumbnail.png` 가운데 주제 이름이 제목에 들어 있는 것(가장 긴 것)."""
    squashed = _squash(title)
    best: tuple[int, str] | None = None
    for name in names:
        match = re.fullmatch(rf"{re.escape(date)}_(.+)_thumbnail\.png", name)
        if not match:
            continue
        topic = _squash(match.group(1))
        if topic and topic in squashed and (best is None or len(topic) > best[0]):
            best = (len(topic), name)
    return best[1] if best else None


def _fit_words(text: str, room: int) -> str:
    words, kept = text.split(), []
    for word in words:
        if len(" ".join([*kept, word])) > room:
            break
        kept.append(word)
    return " ".join(kept) if kept else text[:room]


def folder_name(category: str, title: str, thumbnail: str | None) -> str:
    """`[카테고리] 짧은 이름`(daily-routine.md 산출물 폴더 구조). 썸네일이 있으면 그 주제명을 쓴다."""
    tag = f"[{category.replace(' / ', '·').replace('/', '·') or '미분류'}] "
    if thumbnail:
        short = thumbnail.split("_", 1)[1].rsplit("_thumbnail", 1)[0].replace("-", " ")
    else:
        short = title.split(",")[0]
    short = re.sub(r"\s+", " ", FORBIDDEN.sub("", short)).strip()
    return tag + _fit_words(short, FOLDER_MAX - len(tag))
