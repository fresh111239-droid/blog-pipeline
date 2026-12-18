"""Every rule file that lists blog categories must list the same ones as build_upload.CATEGORIES.

Adding a category touches several files (rules, colours, researcher sources); this test names
the file that was missed.
"""
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from build_upload import CATEGORIES, LEGACY_CATEGORIES, canonical_category  # noqa: E402

COUNT_WORDS = {5: "다섯", 6: "여섯", 7: "일곱", 8: "여덟", 9: "아홉", 10: "열", 14: "열네", 16: "열여섯"}

# 2026-12-12 사용자 안내: 그게 좀 궁금해서 블로그는 아홉 카테고리 중 그날 핫한 3개 글감을 올린다.
BLOG2_CATEGORIES = ("게임", "애니", "방송", "자동차", "스포츠", "AI", "만화", "건강", "연예")


def test_blog2_categories_are_all_registered():
    assert not [c for c in BLOG2_CATEGORIES if c not in CATEGORIES]


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_economy_names_replace_stock_names():
    # 2026-12-12 사용자 안내: 국내주식 → 국내경제, 해외주식 → 해외경제
    assert "국내경제" in CATEGORIES and "해외경제" in CATEGORIES
    assert "국내주식" not in CATEGORIES and "해외주식" not in CATEGORIES
    assert LEGACY_CATEGORIES == {"국내주식": "국내경제", "해외주식": "해외경제"}
    assert canonical_category("해외주식") == "해외경제"
    assert canonical_category("부동산") == "부동산"


@pytest.mark.parametrize("rel", [
    "CLAUDE.md", "guides/daily-routine.md", "guides/tistory-seo-guide.md", ".claude/agents/assembler.md"])
def test_category_lists_match(rel):
    text = read(rel)
    missing = [c for c in CATEGORIES if c not in text]
    assert not missing, f"{rel}에 빠진 카테고리: {missing}"


@pytest.mark.parametrize("rel", ["CLAUDE.md", "guides/daily-routine.md"])
def test_category_count_word_is_current(rel):
    text = read(rel)
    word = COUNT_WORDS[len(CATEGORIES)]
    assert f"{word} 개" in text, f"{rel}에 '카테고리는 {word} 개'가 없다"
    stale = [w for n, w in COUNT_WORDS.items()
             if n != len(CATEGORIES) and w not in word and f"{w} 개에 없는" in text]  # "여섯"은 "열여섯" 안에 있다
    assert not stale, f"{rel}에 옛 개수 표현: {stale}"


def table_rows(text: str) -> set[str]:
    return {m.group(1).strip() for m in re.finditer(r"^\|\s*([^|]+?)\s*\|", text, re.M)}


def test_every_category_has_researcher_sources_and_image_colour():
    sources = table_rows(read(".claude/agents/researcher.md"))
    colours = table_rows(read("guides/image-guide.md"))
    assert not [c for c in CATEGORIES if c not in sources], "researcher.md 출처 표에 없는 카테고리"
    assert not [c for c in CATEGORIES if c not in colours], "image-guide.md 6-2 색 표에 없는 카테고리"
