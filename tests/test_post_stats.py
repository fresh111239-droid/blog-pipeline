import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from post_stats import SUMMARY_LINE_MAX, cover_problems, stats, summary_problems, voice_problems  # noqa: E402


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
    result = stats(make_post(2200, bolds=3))
    assert result["ok"], result["problems"]


def test_too_long_fails():
    result = stats(make_post(3000))
    assert not result["ok"]
    assert any("본문" in p for p in result["problems"])


def test_sources_images_and_headings_not_counted():
    result = stats(make_post(2200))
    assert result["body_chars"] < 2300
    assert result["sections"] == 3


def test_too_many_or_long_bolds_fail():
    result = stats(make_post(2200, bolds=9))
    assert any("굵게" in p for p in result["problems"])
    long_bold = make_post(2200).replace("참고 출처", "**" + "다" * 31 + "**\n참고 출처")
    assert any("30자" in p for p in stats(long_bold)["problems"])


def test_too_many_sections_fail():
    result = stats(make_post(2200, sections=6))
    assert any("소제목" in p for p in result["problems"])


def test_short_body_fails():
    result = stats(make_post(1500))
    assert not result["ok"]
    assert any("2000" in p for p in result["problems"])


def test_source_without_link_fails():
    result = stats(make_post(2200, source="- 기관, 자료명 (2026년 12월 9일)"))
    assert not result["ok"]
    assert any("링크" in p for p in result["problems"])


def test_missing_sources_section_fails():
    text = make_post(2200).split("참고 출처")[0]
    assert any("참고 출처" in p for p in stats(text)["problems"])


def test_highlight_markers_not_counted_and_limits():
    base = make_post(2200)
    marked = base.replace("가" * 600, "가" * 570 + "==" + "나" * 30 + "==", 1)
    assert stats(marked)["body_chars"] == stats(base)["body_chars"]
    assert stats(marked)["highlight_count"] == 1
    too_many = base.replace("참고 출처", "\n".join(f"=={'다' * 20}==" for _ in range(5)) + "\n참고 출처", 1)
    assert any("형광펜" in p for p in stats(too_many)["problems"])
    too_long = base.replace("참고 출처", "==" + "라" * 61 + "==\n참고 출처", 1)
    assert any("형광펜" in p for p in stats(too_long)["problems"])


def test_body_must_be_2000_to_2500_chars():
    # 2026-12-18 사용자 결정: 본문 2,000자 이상 2,500자 이하
    short = stats(make_post(1800))
    assert any("2000" in p for p in short["problems"])
    assert stats(make_post(2000))["ok"], stats(make_post(2000))["problems"]
    assert stats(make_post(2450))["ok"], stats(make_post(2450))["problems"]
    assert any("2500" in p for p in stats(make_post(2700))["problems"])


def test_more_than_ten_images_fails():
    post = make_post(2200).replace(
        "참고 출처", "\n".join(f"![이미지](./images/body-{i}.png)" for i in range(2, 12)) + "\n참고 출처", 1)
    result = stats(post)
    assert result["images"] == 11
    assert any("이미지" in p for p in result["problems"])


def test_hashtags_must_be_ten():
    result = stats(make_post(2200, tags=" ".join(f"#{w}" for w in TAG_WORDS[:9])))
    assert result["hashtags"] == 9
    assert any("해시태그 9개" in p for p in result["problems"])
    assert any("해시태그" in p for p in stats(make_post(2200, tags=""))["problems"])


def test_hashtag_must_appear_in_text_ignoring_spaces():
    spaced = make_post(2200).replace("주택금융공사", "주택 금융공사", 1)
    assert stats(spaced)["ok"], stats(spaced)["problems"]
    outside = make_post(2200, tags=TAGS.replace("#만기", "#부동산투자"))
    assert any("부동산투자" in p for p in stats(outside)["problems"])


def test_hashtag_ignores_punctuation_and_allows_two_body_words():
    hyphen = make_post(2200, tags=TAGS.replace("#만기", "#GMR001")).replace("만기", "GMR-001", 1)
    assert stats(hyphen)["ok"], stats(hyphen)["problems"]
    joined = make_post(2200, tags=TAGS.replace("#만기", "#금리조건"))
    assert stats(joined)["ok"], stats(joined)["problems"]
    ticker = make_post(2200, tags=TAGS.replace("#만기", "#PLTR"))
    assert any("PLTR" in p for p in stats(ticker)["problems"])


def test_relative_dates_fail():
    for word in ("어제", "이번 주", "지난달", "올해", "지난 4일", "내일"):
        post = make_post(2200).replace("가" * 20, f"{word} 발표가 있었다", 1)
        assert any("상대 날짜" in p for p in stats(post)["problems"]), word


def test_relative_date_lookalikes_pass():
    for phrase in ("국민내일배움카드", "2026년 12월 4일", "전년 동기 대비", "같은 기간"):
        post = make_post(2200).replace("가" * 20, phrase, 1)
        assert stats(post)["ok"], (phrase, stats(post)["problems"])


KW = {"main": "보금자리론", "subs": ["금리", "신청"],
      "suggest": {"보금자리론": {"naver": ["보금자리론 금리", "보금자리론 신청", "보금자리론 조건"],
                                 "google": ["보금자리론 자격"]}}}


SUMMARY = ("① 대상: 무주택 가구다.", "② 한도: 주택금융공사가 정한다.", "③ 신청: 앱에서 한다.")


def make_kw_post(title: str = "보금자리론 금리 4.2%, 신청 조건은?",
                 intro: str = "보금자리론 금리는 4.2%다.", uses: int = 3,
                 heads: tuple = ("신청은 어디서 하나", "소득 기준은", "만기는")) -> str:
    parts = ["# " + title, "", intro, "", *SUMMARY, ""]
    per = 2200 // len(heads)
    for i, head in enumerate(heads):
        parts.append(f"▍{i + 1}. {head}")
        word = "보금자리론은 금리 신청 " if i < uses else ""
        parts.append(word + "가" * (per - len(word)))
    parts += ["", "참고 출처", LINKED_SOURCE, "", TAGS]
    return "\n".join(parts)


def kw_problems(text: str, keywords: dict = KW) -> list[str]:
    """Problems other than hashtags (the keyword posts use the shared tag line)."""
    return [p for p in stats(text, keywords)["problems"] if "해시태그" not in p]


def test_keyword_rules_pass():
    assert kw_problems(make_kw_post()) == []


def test_main_keyword_must_lead_title():
    late = make_kw_post(title="PS5 없이 되나? 이번엔 보금자리론 금리")
    assert any("제목" in p and "보금자리론" in p for p in kw_problems(late))
    spaced = make_kw_post(title="보금 자리론 금리 4.2%, 신청 조건은?")
    assert kw_problems(spaced) == []


def test_main_keyword_not_repeated_in_title():
    twice = make_kw_post(title="보금자리론 금리 4.2%, 보금자리론 신청")
    assert any("반복" in p for p in kw_problems(twice))


def test_main_keyword_in_intro():
    assert any("도입" in p for p in kw_problems(make_kw_post(intro="금리는 4.2%다.")))


def test_main_keyword_count_in_body():
    # 2026-12-18: intro 1 + uses -> 2~6 passes, 1 or 7+ fails
    assert any("1회" in p for p in kw_problems(make_kw_post(uses=0)))
    assert kw_problems(make_kw_post(uses=1)) == []
    many = make_kw_post().replace("가" * 40, "보금자리론" * 7, 1)
    assert any("11회" in p for p in kw_problems(many))


def test_keyword_match_ignores_case_and_spaces():
    kw = {"main": "PS 포탈", "subs": ["클라우드", "가격"], "suggest": {}}
    text = make_kw_post(title="PS 포탈, PS5 없이 되나?", intro="ps포탈은 SIE 제품이다.",
                        heads=("클라우드 조건", "가격", "지원 게임"))
    text = text.replace("보금자리론은 금리 신청", "PS 포탈 클라우드 가격")
    # keyword matching ignores case; the separate case rule (style-guide 1-8) still flags "ps"
    assert [p for p in kw_problems(text, kw) if "영문 약어" not in p] == []


def test_sub_keywords_must_be_used():
    no_sub = make_kw_post().replace("신청", "접수")
    assert any("서브 키워드" in p and "신청" in p for p in kw_problems(no_sub))
    no_head = make_kw_post(heads=("어디서 하나", "소득 기준은", "만기는"))
    assert any("소제목" in p for p in kw_problems(no_head))


def test_keyword_file_format():
    assert any("서브 키워드" in p for p in kw_problems(make_kw_post(), {**KW, "subs": ["금리"]}))
    assert any("메인 키워드" in p for p in kw_problems(make_kw_post(), {**KW, "main": ""}))


def test_keywords_must_come_from_suggestions():
    off = {**KW, "subs": ["금리", "중도상환"]}
    post = make_kw_post().replace("신청", "중도상환")
    assert any("자동완성" in p and "중도상환" in p for p in kw_problems(post, off))
    empty = {**KW, "subs": ["금리", "중도상환"], "suggest": {"보금자리론": {"naver": [], "google": []}}}
    assert kw_problems(post, empty) == []
    assert any("자동완성" in n for n in stats(post, empty)["notes"])


def test_missing_keywords_file_is_a_problem(tmp_path):
    from post_stats import load_keywords
    keywords, problems = load_keywords(tmp_path / "draft.md")
    assert keywords is None and any("keywords.json" in p for p in problems)
    (tmp_path / "keywords.json").write_text('{"main": "보금자리론", "subs": ["금리", "신청"]}', encoding="utf-8")
    keywords, problems = load_keywords(tmp_path / "draft.md")
    assert keywords["main"] == "보금자리론" and problems == []


def test_ten_images_passes():
    post = make_post(2200).replace(
        "참고 출처", "\n".join(f"![이미지](./images/body-{i}.png)" for i in range(2, 11)) + "\n참고 출처", 1)
    result = stats(post)
    assert result["images"] == 10 and result["ok"], result["problems"]


# --- 2026-12-13: AI 브리핑·상위 글 공통어·관련 글 (keywords.json: brief, common, related) ---
RELATED = [{"title": "보금자리론 금리 비교 정리", "url": "https://blog.naver.com/econote-333/224500000001"}]


def with_related(post: str, items: list[dict] = RELATED) -> str:
    lines = [f"[{i['title']}]({i['url']})" for i in items]
    return post.replace("\n참고 출처", "\n" + "\n".join(lines) + "\n\n참고 출처", 1)


def test_extra_keyword_lists_are_optional():
    assert kw_problems(make_kw_post()) == []


def test_common_terms_must_be_in_the_body():
    kw = {**KW, "common": ["가나다"]}
    assert any("공통어" in p and "가나다" in p for p in kw_problems(make_kw_post(), kw))
    post = make_kw_post().replace("가" * 30, "가나다 " + "가" * 27, 1)
    assert not any("공통어" in p for p in kw_problems(post, kw))


def test_brief_terms_must_be_in_body_and_in_a_heading():
    kw = {**KW, "brief": ["소득 기준"]}
    assert not any("브리핑" in p for p in kw_problems(make_kw_post(), kw))
    kw_missing = {**KW, "brief": ["없는말"]}
    assert any("브리핑" in p and "없는말" in p for p in kw_problems(make_kw_post(), kw_missing))
    heads_without = make_kw_post(heads=("신청은 어디서 하나", "대상은", "만기는"))
    only_body = {**KW, "brief": ["보금자리론은 금리"]}      # appears in the body text, never in a heading
    assert any("소제목" in p and "브리핑" in p for p in kw_problems(heads_without, only_body))


def test_related_links_must_be_in_the_draft():
    kw = {**KW, "related": RELATED}
    assert any("관련 글" in p for p in kw_problems(make_kw_post(), kw))
    assert not any("관련 글" in p for p in kw_problems(with_related(make_kw_post()), kw))


def test_related_list_format_and_limit():
    bad = {**KW, "related": [{"title": "x"}]}
    assert any("related" in p for p in kw_problems(make_kw_post(), bad))
    many = [{"title": f"글 {i}", "url": f"https://blog.naver.com/econote-333/22450000000{i}"} for i in range(4)]
    assert any("최대 3개" in p for p in kw_problems(with_related(make_kw_post(), many), {**KW, "related": many}))


def test_unconfirmed_sentences_fail():
    # 2026-12-19 사용자 결정: 확인 못 한 내용은 쓰지 않는다
    for phrase in ("시행일은 확인되지 않았다.", "조건은 확인하지 못했다.", "금리는 공개되지 않았다.",
                   "회사는 이유를 밝히지 않았다.", "세부 내용은 나와 있지 않다."):
        post = make_post(2200).replace("가" * 20, phrase, 1)
        assert any("미확인 문장" in p for p in stats(post)["problems"]), phrase


def test_confirmed_future_plan_passes():
    post = make_post(2200).replace("가" * 30, "국토교통부는 세부 기준을 2027년 1월 발표한다고 밝혔다.", 1)
    assert stats(post)["ok"], stats(post)["problems"]


def test_lowercase_acronym_mixed_with_standard_form_fails():
    # 2026-12-27: autocomplete gave "irp", the post kept it next to "IRP"
    post = make_post(2200).replace("## ▍1. 소제목", "## ▍1. 연금저축 irp 세액공제 한도\nIRP 납입분과 irp 한도.")
    result = stats(post)
    assert not result["ok"]
    assert any("irp→IRP" in p for p in result["problems"]), result["problems"]


def test_lowercase_acronym_checked_against_research_form():
    post = make_post(2200).replace("## ▍1. 소제목", "## ▍1. krx 금현물 인출")
    assert any("krx→KRX" in p for p in stats(post, reference="KRX 금시장 (https://krx.co.kr/gold)")["problems"])
    assert not any("krx" in p for p in stats(post)["problems"])  # nothing to compare with -> not flagged


def test_case_check_ignores_links_and_units():
    related = "[연금저축 irp 정리](https://blog.example.com/irp-guide)"
    post = make_post(2200).replace("## ▍1. 소제목", f"## ▍1. IRP 정리\n{related}\n금 1kg 기준.")
    # the link text and URLs are copied titles: never flagged; units stay as research writes them
    result = stats(post, reference="https://x.com/IRP 금 1kg당")
    assert result["ok"], result["problems"]


def test_ordinary_words_and_camel_case_acronyms():
    post = make_post(2200).replace("## ▍1. 소제목", "## ▍1. 챗gpt projects 기능\nbattery pre conditioning.")
    problems = stats(post, reference="ChatGPT Projects, Battery Pre Conditioning")["problems"]
    assert any("gpt→GPT" in p for p in problems), problems
    assert not any("projects→" in p or "pre→" in p for p in problems)


def test_each_form_needs_its_own_part():
    from post_stats import FORMS, form_problems
    plain = "# 제목\n\n도입이다.\n\n▍소제목\n설명이다."
    assert len(FORMS) == 5 and all(form_problems(plain, {"form": f}) for f in FORMS)
    table = "\n| 구분 | 값 |\n|---|---|\n| 시작 | 1월 4일 |\n| 끝 | 1월 19일 |"
    assert form_problems(plain + table, {"form": "비교형"}) == []
    assert form_problems(plain + table, {"form": "일정형"}) == []
    assert form_problems(plain + "\n1. 연다\n2. 고른다\n3. 누른다", {"form": "따라 하기형"}) == []
    assert form_problems(plain + "\n1,000만 원 × 0.03% = 3,000원이다.", {"form": "계산형"}) == []
    assert form_problems(plain + "\n==핵심 문장 2개다.==", {"form": "계산형"})  # highlight marks are not a formula
    assert form_problems(plain + "\n[2026년 비교](https://blog.naver.com/a/1?from=2)", {"form": "계산형"})
    assert form_problems(plain + "\n(5,500만 원 - 1,375만 원) × 15%다.", {"form": "계산형"}) == []
    asks = "# 제목\n\n▍되나?\n된다.\n\n▍얼마인가?\n1만 원이다."
    assert form_problems(asks, {"form": "질문답형"}) == []
    assert form_problems(plain, {"form": "소설형"}) and form_problems(plain, {}) == []


def test_own_check_format():
    from post_stats import own_check_problems
    item = {"what": "앱의 보수 화면", "where": "비용 소제목 아래"}
    assert own_check_problems({"own_check": [item]}) == [] and own_check_problems({}) == []
    assert own_check_problems({"own_check": [item] * 3}) and own_check_problems({"own_check": [{"what": "x"}]})


def summary_post(*lines: str, body: str = "금리는 4.2%다.") -> str:
    return "\n".join(["# 제목", "", "도입이다.", "", *lines, "", "▍소제목", body, "", "참고 출처", LINKED_SOURCE])


def test_three_line_summary_passes():
    assert summary_problems(summary_post("① 금리: 4.2%다.", "② 대상: 무주택 가구다.", "③ 신청: 앱에서 한다.")) == []


def test_summary_needs_exactly_three_numbered_lines():
    assert "0줄" in summary_problems(summary_post())[0]
    assert "2줄" in summary_problems(summary_post("① 금리: 4.2%다.", "② 대상: 무주택 가구다."))[0]
    assert summary_problems(summary_post("① 금리: 4.2%다.", "① 대상: 무주택 가구다.", "③ 신청: 앱에서 한다."))


def test_summary_belongs_above_the_first_heading():
    late = summary_post(body="① 금리: 4.2%다.\n② 대상: 무주택 가구다.\n③ 신청: 앱에서 한다.")
    assert "0줄" in summary_problems(late)[0]


def test_summary_lines_are_labelled_and_short():
    assert "이름" in summary_problems(summary_post("① 4.2%다.", "② 대상: 무주택 가구다.", "③ 신청: 앱에서 한다."))[0]
    long = "③ 신청: " + "가" * SUMMARY_LINE_MAX
    assert "넘는" in summary_problems(summary_post("① 금리: 4.2%다.", "② 대상: 무주택 가구다.", long))[0]


def test_summary_numbers_must_be_explained_in_the_body():
    problems = summary_problems(summary_post("① 금리: 4.2%다.", "② 한도: 3억 원이다.", "③ 신청: 앱에서 한다."))
    assert len(problems) == 1 and "3" in problems[0] and "4.2" not in problems[0]


def test_missing_summary_is_reported_with_keywords():
    without = "\n".join(line for line in make_kw_post().splitlines() if line not in SUMMARY)
    assert any("3줄 요약" in p for p in kw_problems(without))


GOOD = ("① 금리: 4.2%다.", "② 대상: 무주택 가구다.", "③ 신청: 앱에서 한다.")


def test_circled_lines_elsewhere_would_become_a_second_box():
    problems = summary_problems(summary_post(*GOOD, body="금리는 4.2%다.\n① 가입\n② 확인"))
    assert len(problems) == 1 and "2개" in problems[0]
    split = summary_problems(summary_post(GOOD[0], "", "![가](./images/a.png)", "", *GOOD[1:]))
    assert len(split) == 1 and "이미지" in split[0]
    assert "0줄" in summary_problems(summary_post(*("  " + line for line in GOOD)))[0]  # indented: no box


def test_summary_numbers_match_other_ways_of_writing_them():
    lines = ("① 마감: 09:00까지다.", "② 금리: 3.50%다.", "③ 발표: 2027-01-05에 한다.")
    body = "9시에 마감한다. 금리는 3.5%다. 2027년 1월 5일에 발표한다."
    assert summary_problems(summary_post(*lines, body=body)) == []
    assert "30" in summary_problems(summary_post("① 마감: 09:30까지다.", *GOOD[1:], body="9시에 마감한다."))[0]


def test_heading_and_list_numbers_do_not_explain_a_summary_number():
    text = summary_post("① 한도: 3억 원이다.", *GOOD[1:], body="1. 연다\n2. 고른다\n3. 누른다")
    assert "3" in summary_problems(text)[0]


def test_summary_does_not_count_as_the_intro():
    post = make_kw_post(intro="도입이다.").replace("② 한도: 주택금융공사가", "② 한도: 보금자리론은 공사가")
    assert any("도입(첫 소제목 앞)" in p for p in kw_problems(post))


def intro_post(intro: str, *lines: str) -> str:
    return "\n".join(["# 제목", "", intro, "", *lines, "", "▍소제목", "본문이다.", "", "참고 출처", LINKED_SOURCE])


def test_summary_must_not_repeat_the_intro():
    intro = "월간 게임은 구독이 끝나면 쓸 수 없고, 할인 구매작은 구독이 끝나도 계속 쓴다."
    repeated = intro_post(intro, "① 월간 게임: 구독이 끝나면 쓸 수 없다.", "② 할인 구매작: 구독이 끝나도 계속 쓴다.",
                          "③ 취소: 결제한 기간까지 혜택이 남는다.")
    assert any("되풀이" in p for p in summary_problems(repeated))
    added = intro_post(intro, "① 월간 게임: 구독이 끝나면 쓸 수 없다.", "② 취소: 결제한 기간까지 혜택이 남는다.",
                       "③ 카탈로그: 서비스에서 빠진 작품은 따로 사야 한다.")
    assert summary_problems(added) == []  # one line may restate the answer


def voice_post(reported: int, plain: int) -> str:
    told = ["한국 안내는 구독이 끝나면 쓸 수 없다고 적는다."] * reported
    own = ["구독이 끝나면 쓸 수 없다."] * plain
    return "\n\n".join(["# 제목", "도입이다.", "▍소제목", *told, *own, "참고 출처", LINKED_SOURCE])


def test_mostly_reported_sentences_fail():
    assert "전달" in voice_problems(voice_post(8, 11))[0]
    assert voice_problems(voice_post(4, 15)) == []


def test_reported_sentences_in_one_paragraph_are_counted_one_by_one():
    text = voice_post(0, 11).replace("▍소제목", "▍소제목\n\n" + "약관은 환불되지 않는다고 밝혔다. " * 8)
    assert voice_problems(text)


def test_schedule_announcements_are_not_reported_speech():
    text = "\n\n".join(["# 제목", "▍소제목", *["연준은 1월 28일 성명을 발표한다."] * 12])
    assert voice_problems(text) == []


def test_short_text_is_not_judged_by_share():
    assert voice_problems(voice_post(2, 1)) == []


def test_cover_image_does_not_belong_in_the_body():
    for line in ("![카드](./images/thumbnail.png)", "![대표 이미지, 카드](./images/body-1.png)", "[IMAGE : 대표 이미지, 잠긴 게임]"):
        assert "대표 이미지" in cover_problems(f"# 제목\n\n{line}\n\n본문이다.")[0]
        assert any("대표 이미지" in p for p in stats(f"# 제목\n\n{line}\n")["problems"])
    assert cover_problems("# 제목\n\n![비교 표](./images/body-1.png)\n\n대표 이미지는 글 밖에 둔다.") == []


def test_using_and_trying_are_not_reported_speech():
    own = ["할인 구매작은 계속 쓴다.", "앱에서 눌러 봤다.", "두 기기에 나눠 썼다."] * 4
    assert voice_problems("\n\n".join(["# 제목", "▍소제목", *own])) == []
    told = ["약관은 환불이 없다고 쓴다.", "매체는 차이가 작다고 봤다.", "도움말은 지우라고 썼다."] * 4
    assert voice_problems("\n\n".join(["# 제목", "▍소제목", *told]))


def test_summary_line_with_mostly_new_numbers_is_not_a_repeat():
    intro = "청년도약계좌 신청 기간은 12월 2일부터 13일까지다."
    same = "① 신청 기간: 12월 2일부터 13일까지 신청 기간이다."
    later = "② 추가 신청: 청년도약계좌 신청 기간은 1월 2일부터 10일까지다."
    third = "③ 대상: 만 19세부터 34세까지다."
    assert not any("되풀이" in p for p in summary_problems(intro_post(intro, same, later, third)))
    costs = "RSP 비용은 0.20%, SPY 비용은 0.0945%이고 RSP는 종목마다 같은 비중이다."
    lines = ("① 비중: RSP는 종목마다 같은 비중이다.", "② 비용: RSP 0.20%, SPY 0.0945%로 0.1055%p 차이다.", third)
    assert any("되풀이" in p for p in summary_problems(intro_post(costs, *lines)))


def test_reworded_reporting_is_still_counted():
    told = ["일부 기기는 지원한다고 안내돼 있다.", "공단은 마감됐다고 알린다.", "약관에 그렇게 쓰여 있다."] * 4
    assert voice_problems("\n\n".join(["# 제목", "▍소제목", *told]))
