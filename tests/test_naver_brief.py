import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from naver_brief import analyse, parse_brief  # noqa: E402

# Text and links as Naver rendered them on 2026-12-13 (query "넥쏘 주행거리").
NEXO_TEXT = (
    "AI 브리핑\n디 올 뉴 넥쏘의 국내 공인 1회 충전 주행가능거리는 최대 720km입니다.\n네온\n+2\n"
    "주행거리 정보\n공인 주행거리: 720km (18인치 타이어 익스클루시브 트림 기준)\n"
    "기네스 기록: 1,468.95km (일본 공공도로 주행 도전 결과)\n네온\n+2\n"
    "주행거리 차이 원인\n기네스 기록은 연구진이 주행 데이터를 실시간 분석하고 달린 결과로, 기준으로 삼기에는 한계가 있습니다.\n네온\n+1\n"
    "구매 시 참고사항\n수소충전소 위치와 운영시간 등을 함께 고려하는 것이 권장됩니다.\n네온\n+1\n"
    "출처 5건 전체보기\n네온\n네이버 블로그\n넥쏘 기네스 기록 1,468.95km, 공인 주행거리 720km와 다른 이유\n새 창 열림\n"
    "AI 답변으로 정확하지 않은 정보가 포함될 수 있어요.")
NEXO_LINKS = [
    ["네온\n네이버 블로그\n넥쏘 기네스 기록 1,468.95km, 공인 주행거리 720km와 다른 이유\n새 창 열림",
     "https://blog.naver.com/techqio/224511900874"],
    ["전자신문\nnews\n현대차 넥쏘, 한 번 충전으로 1469㎞ 주행…'기네스 신기록'\n새 창 열림",
     "https://n.news.naver.com/mnews/article/030/0003494847?sid=103"],
    ["제네시스 소식\n네이버 블로그\n내 글\n새 창 열림", "https://blog.naver.com/justcurious333/224514423515"],
    ["x", "https://search.naver.com/search.naver?query=a#"],
]


def test_headline_and_headings_without_source_chips():
    brief = parse_brief(NEXO_TEXT, NEXO_LINKS)
    assert brief["headline"].startswith("디 올 뉴 넥쏘의 국내 공인")
    assert brief["headings"] == ["주행거리 정보", "주행거리 차이 원인", "구매 시 참고사항"]
    assert not any(line in ("네온", "+2", "+1") for line in brief["body"])


def test_label_lines_with_colon_are_body_not_headings():
    brief = parse_brief(NEXO_TEXT, NEXO_LINKS)
    assert "공인 주행거리: 720km (18인치 타이어 익스클루시브 트림 기준)" in brief["body"]


def test_sources_are_listed_and_own_posts_are_flagged():
    sources = parse_brief(NEXO_TEXT, NEXO_LINKS)["sources"]
    assert [s["kind"] for s in sources] == ["blog", "other", "blog"]   # the "#" self link is dropped
    assert sources[0]["title"].startswith("넥쏘 기네스 기록")
    assert sources[0]["url"] == "https://blog.naver.com/techqio/224511900874" and not sources[0]["own"]
    assert sources[2]["own"] is True


def test_folded_box_without_sources_still_parses():
    text = "AI 브리핑\n더스크블러드는 2027년 3월 18일에 출시될 예정입니다.\n더스크블러드 출시일 및 주요 정보\n최대 8명이 참여한다.\n크위스\n+1\n펼쳐서 더보기"
    brief = parse_brief(text, [])
    assert brief["headline"].endswith("예정입니다.")
    assert brief["headings"] == ["더스크블러드 출시일 및 주요 정보"]
    assert brief["sources"] == []


def test_analyse_with_no_brief_still_gives_title_terms():
    titles = ["넥쏘 기네스 기록", "넥쏘 기네스 신기록 달성", "기네스 넥쏘 수소"]
    result = analyse("넥쏘 주행거리", None, titles)
    assert result["brief"] is None and result["brief_terms"] == []
    assert result["common_terms"] == [["기네스", 3]]


def test_analyse_brief_terms_come_from_headings_not_the_query():
    result = analyse("넥쏘 주행거리", parse_brief(NEXO_TEXT, NEXO_LINKS), [])
    assert result["brief_terms"] == ["정보", "차이", "원인", "구매", "참고사항"]


# 2026-12-13, query "더스크블러드 출시일": ad cards sit inside the box and must not become headings.
DUSK_TEXT = (
    "AI 브리핑\n더스크블러드의 구체적인 출시일은 아직 공개되지 않았습니다.\n경향게임스\n+2\n"
    "출시 일정 및 연기 사유\n프롬소프트웨어는 2027년으로 변경한다고 발표했습니다.\n경향게임스\n+3\n"
    "게임 정보\n새 창 열림\n디스이즈게임\n새 창 열림\n"
    "더스크블러드를 즐기기 위한 닌텐도 스위치2 기기를 찾고 계신가요?\nCJ온스타일\n"
    "CJ온스타일에서 온 가족이 함께 즐기는 닌텐도 스위치2를 구매해보세요.\n새 창 열림\n"
    "출처 1건 전체보기\n경향게임스\nnews\n프롬소프트웨어 '더스크블러드', 2027년으로 출시 연기\n새 창 열림")
DUSK_LINKS = [
    ["디스이즈게임\n새 창 열림", "http://blog.naver.com/thisisgame/223825428323"],
    ["디스이즈게임\n새 창 열림", "http://blog.naver.com/thisisgame/223825428323"],
    ["CJ온스타일\nCJ온스타일에서 온 가족이 즐기는 스위치2를 구매해보세요.\n새 창 열림", "https://ader.naver.com/v1/abc"],
    ["경향게임스\nnews\n프롬소프트웨어 '더스크블러드', 2027년으로 출시 연기\n새 창 열림", "https://www.khgames.co.kr/news/articleView.html?idxno=309851"],
]


def test_ad_cards_are_not_headings_or_sources():
    brief = parse_brief(DUSK_TEXT, DUSK_LINKS)
    assert brief["headings"] == ["출시 일정 및 연기 사유", "게임 정보"]
    urls = [s["url"] for s in brief["sources"]]
    assert not any("ader.naver.com" in u for u in urls)
    assert len(urls) == len(set(urls))            # the same blog post listed twice counts once


# 2026-12-13, query "12월 초 수출 반도체": table rows and single-source chips without "+N".
EXPORT_TEXT = (
    "AI 브리핑\n2026년 12월 1~10일 반도체 수출액은 약 181억 달러로 증가했습니다.\nVLSI Korea\n+1\n"
    "수출 실적 요약\n12월 1~10일 수출입 현황(통관 기준 잠정치)은 다음과 같습니다.\nVLSI Korea\n"
    "항목\t2026년 12월 초순\t전년 동기 대비 증감\n전체 수출액\t377억 달러\t+83.4%\n"
    "12월 초순 반도체 수출액 및 비중\nVLSI Korea\n주요 특징\n반도체 수출은 역대 최대치를 기록했습니다.\nVLSI Korea\n+3\n"
    "출처 2건 전체보기\nVLSI Korea\n한국 반도체 수출 12월 초순 181억 달러\n새 창 열림\n"
    "귀폭섭이\n네이버 블로그\n2026년 12월 1~10일 수출입 분석\n새 창 열림")


def test_table_rows_and_source_names_are_not_headings():
    brief = parse_brief(EXPORT_TEXT, [])
    assert brief["headings"] == ["수출 실적 요약", "12월 초순 반도체 수출액 및 비중", "주요 특징"]


def test_card_labels_do_not_become_source_titles():
    links = [["귀폭섭이\n네이버 블로그\n새 창 열림", "https://blog.naver.com/abc/1"]]
    assert parse_brief(EXPORT_TEXT, links)["sources"][0]["title"] == "귀폭섭이"
    full = [["귀폭섭이\n네이버 블로그\n2026년 12월 1~10일 수출입 분석\n새 창 열림", "https://blog.naver.com/abc/1"]]
    assert parse_brief(EXPORT_TEXT, full)["sources"][0]["title"] == "2026년 12월 1~10일 수출입 분석"


def test_jamo_only_lines_are_not_headings():
    assert parse_brief("AI 브리핑\n답 문장입니다.\nㅁㅁ\n출처 1건 전체보기", [])["headings"] == []
