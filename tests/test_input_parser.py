"""입력 md → 글감 목록. 형식이 날마다 조금씩 달라(분야 · 상태 / 카테고리·상태 / 분류·상태) 모두 읽어야 한다."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.input_parser import folder_name, match_thumbnail, parse_input  # noqa: E402

BRIEF = """# 2026-12-16 | moneyindex 취재 데이터

## 최우선 글감
게시 대상: 머니인덱스

### [의정부법조타운 S3 청약, 신생아 특별공급과 일반공급은 언제 접수하나]

- **분류·상태** 부동산 · LH 최초 12월 4일 공고.
- **확인 근거** 특별공급 접수는 12월 16일 17시까지다.
- **공식 원문** [LH S3 정정공고](https://apply.lh.or.kr/a?panId=1) · [LH 안내](https://apply.lh.or.kr/b)
- **네이버 검색·글 작성 인계** AI 브리핑 표시. 주 검색어 **의정부법조타운 S3 청약 일정**, 보조 **신생아 특별공급**, **S3 분양가**. 유형별 날짜 표.
- **관련 글 카드** 장기안심주택 신청
  - https://blog.naver.com/econote-333/224516986578

### [개인통관고유부호 갱신, 2027년 언제 만료되나]

- **카테고리·상태** 대출 / 정책 · 관세청 안내.
- **공식 원문** [관세청 보도자료](https://www.customs.go.kr/x) · [전자통관](https://unipass.customs.go.kr)

### [KRX 금현물은 1g씩 사는데]

- **분야 · 상태** 국내주식 · 거래소 안내.
- **공식 원문** [KRX](https://regulation.krx.co.kr/a)

### [네 번째 최우선 글감은 쓰지 않는다]

- **분류·상태** 부동산 · 무시.

## 국내경제
최우선 글감 3번 참고.

## 그게 좀 궁금해서
게시 대상: 그게 좀 궁금해서

### [2027 캐스퍼 일렉트릭 278·315·295km, 배터리와 휠 조건은]

- **분류·상태** 자동차 · 제원 확인.
- **공식 원문** [현대차 제원표](https://casper.hyundai.com/spec)
"""

OLD_FORMAT = """# 2026-12-12 | moneyindex 취재 데이터

## 최우선 글감

### [코스트코 순매출 12.7% 증가]

- **분야 · 상태** 해외주식 · 실적 발표.
- **공식 원문** [코스트코 IR](https://investor.costco.com/news/1)

## 자동차

### [넥쏘 수소 한 번에 1,468.95km]

- **발표일 · 상태** 12월 11일 공개.
- **공식 원문** [현대차그룹](https://www.hyundaimotorgroup.com/k/1)

## 게임

### [스위치 2 독점 더스크블러즈]

- **발표일 · 상태** 출시 발표.
"""


def test_date_from_first_line():
    assert parse_input(BRIEF).date == "2026-12-16"


def test_takes_three_moneyindex_and_justcurious_in_order():
    topics = parse_input(BRIEF).topics
    titles = [t.title for t in topics]
    assert titles == [
        "의정부법조타운 S3 청약, 신생아 특별공급과 일반공급은 언제 접수하나",
        "개인통관고유부호 갱신, 2027년 언제 만료되나",
        "KRX 금현물은 1g씩 사는데",
        "2027 캐스퍼 일렉트릭 278·315·295km, 배터리와 휠 조건은",
    ]
    assert [t.blog for t in topics] == ["moneyindex"] * 3 + ["그게 좀 궁금해서"]


def test_category_from_any_label_and_legacy_name():
    cats = [t.category for t in parse_input(BRIEF).topics]
    assert cats == ["부동산", "대출 / 정책", "국내경제", "자동차"]


def test_official_links_only_not_related_posts():
    first = parse_input(BRIEF).topics[0]
    assert first.links == ("https://apply.lh.or.kr/a?panId=1", "https://apply.lh.or.kr/b")
    assert first.related_links == ("https://blog.naver.com/econote-333/224516986578",)


def test_search_hints():
    first = parse_input(BRIEF).topics[0]
    assert first.main_hint == "의정부법조타운 S3 청약 일정"
    assert first.sub_hints == ("신생아 특별공급", "S3 분양가")
    assert parse_input(BRIEF).topics[1].main_hint == ""


def test_raw_block_kept_for_input_md():
    first = parse_input(BRIEF).topics[0]
    assert first.raw.startswith("### [의정부법조타운")
    assert "개인통관고유부호" not in first.raw


def test_old_format_category_from_section():
    topics = parse_input(OLD_FORMAT).topics
    assert [(t.category, t.blog) for t in topics] == [
        ("해외경제", "moneyindex"), ("자동차", "그게 좀 궁금해서"), ("게임", "그게 좀 궁금해서"),
    ]
    assert topics[2].links == ()


def test_thumbnail_match_ignores_hyphens_and_spaces():
    names = ["2026-12-16_더-뉴-싼타페_thumbnail.png", "2026-12-16_KRX-금현물_thumbnail.png",
             "2026-12-15_KRX-금현물_thumbnail.png"]
    assert match_thumbnail("KRX 금현물은 1g씩 사는데", "2026-12-16", names) == "2026-12-16_KRX-금현물_thumbnail.png"
    assert match_thumbnail("더 뉴 싼타페 페이스리프트", "2026-12-16", names) == "2026-12-16_더-뉴-싼타페_thumbnail.png"
    assert match_thumbnail("넷플릭스 광고형", "2026-12-16", names) is None


def test_folder_name_uses_thumbnail_topic_then_title():
    assert folder_name("대출 / 정책", "개인통관고유부호 갱신, 2027년", "2026-12-16_개인통관고유부호_thumbnail.png") \
        == "[대출·정책] 개인통관고유부호"
    assert folder_name("자동차", "2027 캐스퍼 일렉트릭 278·315·295km, 배터리와 휠", None) \
        == "[자동차] 2027 캐스퍼 일렉트릭"  # 30자를 넘으면 낱말 단위로 자른다


def test_folder_name_strips_forbidden_and_limits_length():
    name = folder_name("AI", 'A/B:C*D?"E<F>G|' + "가" * 40, None)
    assert not any(ch in name for ch in '/\\:*?"<>|')
    assert len(name) <= 30
