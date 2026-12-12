import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from post_stats import stats  # noqa: E402


LINKED_SOURCE = "- [기관, 자료명 (2026년 12월 9일)](https://example.go.kr/a)"
TAG_WORDS = ["금리", "대출", "주택금융공사", "보금자리론", "신청", "조건", "한도", "소득", "만기", "중도상환"]
TAGS = " ".join(f"#{w}" for w in TAG_WORDS)


def make_post(body_chars: int, bolds: int = 0, sections: int = 3,
              source: str = LINKED_SOURCE, tags: str = TAGS) -> str:
    parts = ["# " + " ".join(TAG_WORDS), ""]
    per_section = body_chars // sections
    for i in range(sections):
        parts.append(f"## ▍{i + 1}. 소제목")
        parts.append("가" * per_section)
    for _ in range(bolds):
        parts.append("**12.3%**")
    parts += ["![이미지](./images/body-1.png)", "", "참고 출처", source + "나" * 500, "", tags]
    return "\n".join(parts)


def test_within_limits_passes():
    result = stats(make_post(1800, bolds=3))
    assert result["ok"], result["problems"]


def test_too_long_fails():
    result = stats(make_post(3500))
    assert not result["ok"]
    assert any("본문" in p for p in result["problems"])


def test_sources_images_and_headings_not_counted():
    result = stats(make_post(1800))
    assert result["body_chars"] < 1900
    assert result["sections"] == 3


def test_too_many_or_long_bolds_fail():
    result = stats(make_post(1800, bolds=9))
    assert any("굵게" in p for p in result["problems"])
    long_bold = make_post(1800).replace("참고 출처", "**" + "다" * 31 + "**\n참고 출처")
    assert any("30자" in p for p in stats(long_bold)["problems"])


def test_too_many_sections_fail():
    result = stats(make_post(1800, sections=6))
    assert any("소제목" in p for p in result["problems"])


def test_short_body_fails():
    result = stats(make_post(1200))
    assert not result["ok"]
    assert any("1500" in p for p in result["problems"])


def test_source_without_link_fails():
    result = stats(make_post(1800, source="- 기관, 자료명 (2026년 12월 9일)"))
    assert not result["ok"]
    assert any("링크" in p for p in result["problems"])


def test_missing_sources_section_fails():
    text = make_post(1800).split("참고 출처")[0]
    assert any("참고 출처" in p for p in stats(text)["problems"])


def test_highlight_markers_not_counted_and_limits():
    base = make_post(1800)
    marked = base.replace("가" * 600, "가" * 570 + "==" + "나" * 30 + "==", 1)
    assert stats(marked)["body_chars"] == stats(base)["body_chars"]
    assert stats(marked)["highlight_count"] == 1
    too_many = base.replace("참고 출처", "\n".join(f"=={'다' * 20}==" for _ in range(5)) + "\n참고 출처", 1)
    assert any("형광펜" in p for p in stats(too_many)["problems"])
    too_long = base.replace("참고 출처", "==" + "라" * 61 + "==\n참고 출처", 1)
    assert any("형광펜" in p for p in stats(too_long)["problems"])


def test_2500_chars_passes_after_limit_raised():
    result = stats(make_post(2500))
    assert result["ok"], result["problems"]


def test_more_than_ten_images_fails():
    post = make_post(1800).replace(
        "참고 출처", "\n".join(f"![이미지](./images/body-{i}.png)" for i in range(2, 12)) + "\n참고 출처", 1)
    result = stats(post)
    assert result["images"] == 11
    assert any("이미지" in p for p in result["problems"])


def test_ten_images_passes():
    post = make_post(1800).replace(
        "참고 출처", "\n".join(f"![이미지](./images/body-{i}.png)" for i in range(2, 11)) + "\n참고 출처", 1)
    result = stats(post)
    assert result["images"] == 10 and result["ok"], result["problems"]
