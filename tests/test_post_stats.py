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
    result = stats(make_post(3300, bolds=3))
    assert result["ok"], result["problems"]


def test_too_long_fails():
    result = stats(make_post(4500))
    assert not result["ok"]
    assert any("본문" in p for p in result["problems"])


def test_sources_images_and_headings_not_counted():
    result = stats(make_post(3300))
    assert result["body_chars"] < 3400
    assert result["sections"] == 3


def test_too_many_or_long_bolds_fail():
    result = stats(make_post(3300, bolds=9))
    assert any("굵게" in p for p in result["problems"])
    long_bold = make_post(3300).replace("참고 출처", "**" + "다" * 31 + "**\n참고 출처")
    assert any("30자" in p for p in stats(long_bold)["problems"])


def test_too_many_sections_fail():
    result = stats(make_post(3300, sections=6))
    assert any("소제목" in p for p in result["problems"])


def test_short_body_fails():
    result = stats(make_post(1200))
    assert not result["ok"]
    assert any("3000" in p for p in result["problems"])


def test_source_without_link_fails():
    result = stats(make_post(3300, source="- 기관, 자료명 (2026년 12월 9일)"))
    assert not result["ok"]
    assert any("링크" in p for p in result["problems"])


def test_missing_sources_section_fails():
    text = make_post(3300).split("참고 출처")[0]
    assert any("참고 출처" in p for p in stats(text)["problems"])


def test_highlight_markers_not_counted_and_limits():
    base = make_post(3300)
    marked = base.replace("가" * 600, "가" * 570 + "==" + "나" * 30 + "==", 1)
    assert stats(marked)["body_chars"] == stats(base)["body_chars"]
    assert stats(marked)["highlight_count"] == 1
    too_many = base.replace("참고 출처", "\n".join(f"=={'다' * 20}==" for _ in range(5)) + "\n참고 출처", 1)
    assert any("형광펜" in p for p in stats(too_many)["problems"])
    too_long = base.replace("참고 출처", "==" + "라" * 61 + "==\n참고 출처", 1)
    assert any("형광펜" in p for p in stats(too_long)["problems"])


def test_minimum_is_3000_chars():
    # 2026-12-12 사용자 결정: 본문 3,000자 이상 3,500자 이하
    short = stats(make_post(2700))
    assert any("3000" in p for p in short["problems"])
    assert stats(make_post(3000))["ok"], stats(make_post(3000))["problems"]
    assert stats(make_post(3450))["ok"], stats(make_post(3450))["problems"]
    assert any("3500" in p for p in stats(make_post(3600))["problems"])


def test_more_than_ten_images_fails():
    post = make_post(3300).replace(
        "참고 출처", "\n".join(f"![이미지](./images/body-{i}.png)" for i in range(2, 12)) + "\n참고 출처", 1)
    result = stats(post)
    assert result["images"] == 11
    assert any("이미지" in p for p in result["problems"])


def test_hashtags_must_be_ten():
    result = stats(make_post(3300, tags=" ".join(f"#{w}" for w in TAG_WORDS[:9])))
    assert result["hashtags"] == 9
    assert any("해시태그 9개" in p for p in result["problems"])
    assert any("해시태그" in p for p in stats(make_post(3300, tags=""))["problems"])


def test_hashtag_must_appear_in_text_ignoring_spaces():
    spaced = make_post(3300).replace("주택금융공사", "주택 금융공사", 1)
    assert stats(spaced)["ok"], stats(spaced)["problems"]
    outside = make_post(3300, tags=TAGS.replace("#만기", "#부동산투자"))
    assert any("부동산투자" in p for p in stats(outside)["problems"])


def test_hashtag_ignores_punctuation_and_allows_two_body_words():
    hyphen = make_post(3300, tags=TAGS.replace("#만기", "#GMR001")).replace("만기", "GMR-001", 1)
    assert stats(hyphen)["ok"], stats(hyphen)["problems"]
    joined = make_post(3300, tags=TAGS.replace("#만기", "#금리조건"))
    assert stats(joined)["ok"], stats(joined)["problems"]
    ticker = make_post(3300, tags=TAGS.replace("#만기", "#PLTR"))
    assert any("PLTR" in p for p in stats(ticker)["problems"])


def test_relative_dates_fail():
    for word in ("어제", "이번 주", "지난달", "올해", "지난 4일", "내일"):
        post = make_post(3300).replace("가" * 20, f"{word} 발표가 있었다", 1)
        assert any("상대 날짜" in p for p in stats(post)["problems"]), word


def test_relative_date_lookalikes_pass():
    for phrase in ("국민내일배움카드", "2026년 12월 4일", "전년 동기 대비", "같은 기간"):
        post = make_post(3300).replace("가" * 20, phrase, 1)
        assert stats(post)["ok"], (phrase, stats(post)["problems"])


def test_ten_images_passes():
    post = make_post(3300).replace(
        "참고 출처", "\n".join(f"![이미지](./images/body-{i}.png)" for i in range(2, 11)) + "\n참고 출처", 1)
    result = stats(post)
    assert result["images"] == 10 and result["ok"], result["problems"]
