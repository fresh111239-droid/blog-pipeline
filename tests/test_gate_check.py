import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from gate_check import check_factcheck, check_research, parse_sources  # noqa: E402


def _research(sources: int = 8, domains: int = 8, extra: str = "") -> str:
    kinds = ["A·공식", "B·언론", "C·커뮤니티"]
    lines = [
        f"{i + 1}. [{kinds[i % 3]}] 기관{i}, 제목 (2026-12-01) — https://www.site{i % domains}.go.kr/a{i}"
        for i in range(sources)
    ]
    return (
        "# 주제 리서치\n\n## 요약\n내용\n\n## 9. 용어 정의\n| 용어 | 정의 | 출처 |\n\n"
        "## 평가와 비판\n비판 내용\n\n" + extra + "## 13. 참고 소스\n" + "\n".join(lines) + "\n"
    )


def test_research_passes_with_enough_sources():
    result = check_research(_research())
    assert result["ok"], result["problems"]
    assert result["opened_sources"] == 8


def test_numbered_headings_are_read():
    assert len(parse_sources(_research(9))) == 9


def test_too_few_sources_fail():
    result = check_research(_research(sources=5))
    assert not result["ok"]
    assert any("5개" in p for p in result["problems"])


def test_unopened_sources_do_not_count():
    text = _research(9).replace("기관0, 제목", "기관0, 제목 (미열람)")
    assert check_research(text)["opened_sources"] == 8


def test_one_domain_over_half_fails():
    result = check_research(_research(sources=8, domains=1))
    assert any("도메인" in p for p in result["problems"])


def test_subdomains_count_as_one_site():
    text = _research(8).replace("www.site1.go.kr", "m.site0.go.kr").replace("www.site2.go.kr", "www.site0.go.kr")
    assert check_research(text)["top_site"]["name"] == "site0.go.kr"


def test_missing_glossary_fails():
    result = check_research(_research().replace("용어 정의", "정리"))
    assert any("용어 정의" in p for p in result["problems"])


def test_policy_category_needs_reader_questions():
    result = check_research(_research(), category="대출 / 정책")
    assert any("독자 질문" in p for p in result["problems"])
    with_questions = check_research(_research(extra="## 독자 질문\n| 순위 |\n\n"), category="대출 / 정책")
    assert with_questions["ok"], with_questions["problems"]


def test_stray_script_flagged():
    result = check_research(_research(extra="깨진 글자 привет\n\n"))
    assert any("깨진 글자" in p for p in result["problems"])


def test_long_file_warns_but_does_not_block():
    result = check_research(_research(extra="가" * 31_000 + "\n\n"))
    assert result["ok"]
    assert result["warnings"]


def test_fetch_markers_are_listed():
    result = check_research(_research(extra="[렌더링 필요] https://example.go.kr\n\n"))
    assert result["needs_fetch"] == ["[렌더링 필요] https://example.go.kr"]


FACT_OK = "# x\n\n## 글 검수: PASS\n- 표\n\n## 이미지에 쓸 수 있는 사실\n- a\n\n## 이미지 검수: PASS\n"


def test_factcheck_pass():
    result = check_factcheck(FACT_OK)
    assert result["ok"], result["problems"]
    assert result["text_verdict"] == result["image_verdict"] == "PASS"


def test_factcheck_text_fail():
    assert not check_factcheck(FACT_OK.replace("글 검수: PASS", "글 검수: FAIL"))["ok"]


def test_factcheck_image_fail_then_recheck_pass():
    text = FACT_OK.replace("이미지 검수: PASS", "이미지 검수: FAIL\n\n### 재검수 (body-1): PASS\n")
    assert check_factcheck(text)["ok"]


def test_factcheck_image_pass_with_first_round_note():
    text = FACT_OK.replace("이미지 검수: PASS", "이미지 검수: PASS (1차 FAIL → 수정 후 PASS)")
    assert check_factcheck(text)["image_verdict"] == "PASS"


def test_factcheck_requires_image_facts_section():
    result = check_factcheck(FACT_OK.replace("이미지에 쓸 수 있는 사실", "기타"))
    assert any("이미지에 쓸 수 있는 사실" in p for p in result["problems"])


def test_factcheck_pending_item_blocks_but_empty_one_does_not():
    assert not check_factcheck(FACT_OK + "\n- 사람이 확인할 것: 시행일\n")["ok"]
    assert check_factcheck(FACT_OK + "\n- 사람이 확인할 것: 없음\n")["ok"]
