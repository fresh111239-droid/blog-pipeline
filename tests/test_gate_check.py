import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import pytest

from gate_check import check_factcheck, check_photos, check_reader, check_research, main, parse_sources  # noqa: E402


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


def _photo_post(tmp_path, photos: int = 0, rows: int = 0, fails: int = 0) -> Path:
    images = tmp_path / "images"
    images.mkdir(exist_ok=True)
    body = "\n\n".join(f"![장면](./images/body-{i}.png)\n\n*사진: 매체{i}*" for i in range(photos))
    (tmp_path / "draft.md").write_text("# 제목\n\n" + body, encoding="utf-8")
    if rows:
        (images / "ext-sources.md").write_text("".join(
            f"| news-{i}.jpg | https://img.kr/{i}.jpg | https://a.kr/{i} | 없음 |\n" for i in range(rows)), encoding="utf-8")
    if fails:
        (images / "photo-tries.md").write_text("".join(f"| https://b.kr/{i} | 403 |\n" for i in range(fails)), encoding="utf-8")
    return tmp_path


def test_photos_need_two_in_the_post_or_enough_tries(tmp_path):
    none = check_photos(_photo_post(tmp_path))
    assert not none["ok"] and "0장" in none["problems"][0]
    assert check_photos(_photo_post(tmp_path, photos=2))["ok"]


def test_photo_tries_count_received_and_failed_pages_once(tmp_path):
    tried = check_photos(_photo_post(tmp_path, rows=2, fails=2))
    assert tried["ok"] and tried["tries"] == 4
    (tmp_path / "images" / "photo-tries.md").write_text("| https://b.kr/0 | 403 |\n" * 5, encoding="utf-8")
    assert check_photos(tmp_path)["tries"] == 3


def test_photos_without_a_draft_fail(tmp_path):
    assert not check_photos(tmp_path)["ok"]


def test_tistory_pass_does_not_hide_an_image_fail():
    text = FACT_OK.replace("이미지 검수: PASS", "이미지 검수: FAIL") + "\n## 티스토리 검수: PASS\n"
    result = check_factcheck(text)
    assert not result["ok"] and result["image_verdict"] == "FAIL"
    assert check_factcheck(FACT_OK + "\n## 티스토리 검수: PASS\n")["ok"]


def test_one_page_under_several_addresses_is_one_try(tmp_path):
    _photo_post(tmp_path, photos=1)
    same = ["https://a.kr/1", "https://a.kr/1/", "https://a.kr/1#top", "https://a.kr/1?utm_source=x"]
    other = ["https://a.kr/view?id=1", "https://a.kr/view?id=2"]
    (tmp_path / "images" / "photo-tries.md").write_text("".join(f"| {u} | 안 맞음 |\n" for u in same + other), encoding="utf-8")
    result = check_photos(tmp_path)
    assert result["tries"] == 3 and not result["ok"]


def _reader_post(folder, reader, draft="구독료 할인과는 다른 개념이다.\n\n**다음 결제일** 전에 취소한다.", tistory=None):
    (folder / "images").mkdir(parents=True, exist_ok=True)
    (folder / "draft.md").write_text(draft, encoding="utf-8")
    if tistory is not None:
        (folder / "tistory.md").write_text(tistory, encoding="utf-8")
    (folder / "reader.md").write_text("# 독자 검사\n\n" + reader, encoding="utf-8")


def test_reader_fix_is_measured_against_the_copy_before_it(tmp_path):
    note = '## 글 읽기: FIX\n\n1. [글] "다음 결제일 전에" | 언제인지 모른다 | 날짜 예를 넣는다\n'
    was, now = tmp_path / "was", tmp_path / "now"
    _reader_post(was, note)
    _reader_post(now, note)
    assert check_reader(now)["ok"]  # before the fix: the note is usable (** in the draft is ignored)
    result = check_reader(now, was=was)
    assert not result["ok"] and (result["items"], result["open"]) == (1, 1)
    (now / "draft.md").write_text("1월 3일이 결제일이면 1월 2일까지 취소한다.", encoding="utf-8")
    assert check_reader(now, was=was)["ok"]


def test_reader_quote_that_is_not_in_the_post_is_a_problem(tmp_path):
    _reader_post(tmp_path, '## 글 읽기: FIX\n\n1. [글] "없는 문장이다" | 모른다 | 뺀다\n')
    assert any("없는 말" in p for p in check_reader(tmp_path)["problems"])


def test_reader_pass_and_link_notes_do_not_block(tmp_path):
    _reader_post(tmp_path, '## 글 읽기: PASS\n\n## 화면 확인: PASS\n\n1. [링크] "CES 일정" | 상관없다 | 보고에만\n')
    assert check_reader(tmp_path)["ok"]
    page = check_reader(tmp_path, "page")
    assert page["ok"] and page["links"] == ["CES 일정"]


@pytest.mark.parametrize("reader", [
    "", "## 글 읽기\n", "## 글 읽기: FIX\n\n고칠 것이 많다\n",
    '## 글 읽기: PASS\n\n1. [글] "구독료 할인" | 모른다 | 뺀다\n', "## 글 읽기: FIX\n\n1. 문장이 어렵다\n"])
def test_reader_note_the_tool_cannot_use_is_a_problem(tmp_path, reader):
    _reader_post(tmp_path, reader)
    assert not check_reader(tmp_path)["ok"]


def test_reader_page_part_looks_at_the_tistory_post_too(tmp_path):
    note = '## 글 읽기: PASS\n\n## 화면 확인: FIX\n\n1. [글] "현물로 환매한다" | 모른다 | 푼다\n'
    _reader_post(tmp_path, note, tistory="ETF는 현물로 환매한다.")
    assert check_reader(tmp_path, "page")["ok"]
    assert check_reader(tmp_path, "page", was=tmp_path)["open"] == 1


def test_reader_image_item_closes_when_the_picture_is_remade_or_used_less(tmp_path):
    note = '## 글 읽기: PASS\n\n## 화면 확인: FIX\n\n1. [이미지] "body-1.png" | 두 번 나온다 | 하나를 뺀다\n'
    line = "![표](./images/body-1.png)"
    was, now = tmp_path / "was", tmp_path / "now"
    for folder in (was, now):
        _reader_post(folder, note, draft=f"{line}\n\n{line}")
        (folder / "images" / "body-1.png").write_bytes(b"old")
    assert check_reader(now, "page", was=was)["open"] == 1
    (now / "images" / "body-1.png").write_bytes(b"new")
    assert check_reader(now, "page", was=was)["ok"]
    (now / "images" / "body-1.png").write_bytes(b"old")
    (now / "draft.md").write_text(line, encoding="utf-8")
    assert check_reader(now, "page", was=was)["ok"]


def test_reader_question_is_listed_but_not_measured(tmp_path):
    _reader_post(tmp_path, '## 글 읽기: FIX\n\n1. [질문] "환불은 되나?" | 취소하면 바로 생긴다 | 취소 절에 답한다\n')
    result = check_reader(tmp_path, was=tmp_path)
    assert result["ok"] and result["verdict"] == "FIX" and result["questions"] == ["환불은 되나?"]


def test_reader_command_exit_code(tmp_path, capsys):
    assert main(["reader", str(tmp_path)]) == 1  # no reader.md
    _reader_post(tmp_path, '## 글 읽기: FIX\n\n1. [글] "다른 개념이다" | 모른다 | 뺀다\n')
    assert main(["reader", str(tmp_path)]) == 0
    assert main(["reader", str(tmp_path), "--was", str(tmp_path)]) == 1
