import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from post_stats import stats  # noqa: E402


def make_post(body_chars: int, bolds: int = 0, sections: int = 3) -> str:
    parts = ["# 제목", ""]
    per_section = body_chars // sections
    for i in range(sections):
        parts.append(f"## ▍{i + 1}. 소제목")
        parts.append("가" * per_section)
    for _ in range(bolds):
        parts.append("**12.3%**")
    parts += ["![이미지](./images/body-1.png)", "", "참고 출처", "- " + "나" * 500]
    return "\n".join(parts)


def test_within_limits_passes():
    result = stats(make_post(1800, bolds=3))
    assert result["ok"], result["problems"]


def test_too_long_fails():
    result = stats(make_post(3000))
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


def test_short_body_is_note_not_failure():
    result = stats(make_post(900))
    assert result["ok"]
    assert result["notes"]
