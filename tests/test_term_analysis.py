import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from term_analysis import common_terms, heading_terms, strip_particle, tokenize  # noqa: E402

TITLES = [
    "넥쏘 기네스 기록 1,468.95km, 공인 주행거리 720km와 다른 이유",
    "수소 한 번 충전에 1,468.95km 달린 넥쏘, 공인 720km와 왜 다를까?",
    "\"공인 720km인데 1,468km?\" 넥쏘 주행거리 기네스 기록, 어떻게 달렸을까",
    "현대차 넥쏘, 한 번 충전으로 1469㎞ 주행 기네스 신기록",
]


def test_particles_are_stripped_only_when_a_stem_remains():
    assert strip_particle("기록이", {"기록"}) == "기록"      # weak particle: the stem was seen alone
    assert strip_particle("기록이") == "기록이"
    assert strip_particle("주행거리는") == "주행거리"
    assert strip_particle("차이") == "차이"      # two letters: not a particle case
    assert strip_particle("넥쏘") == "넥쏘"
    assert strip_particle("720km") == "720km"


def test_nouns_that_end_like_particles_are_kept():
    terms = dict(common_terms(["닌텐도 스위치2 가격", "닌텐도 더스크블러드", "닌텐도 한정판 본체"], min_docs=3))
    assert terms == {"닌텐도": 3}


def test_numbers_with_thousand_separators_stay_whole():
    assert "1468.95km" in tokenize("한 번에 1,468.95km 달렸다")


def test_tokenize_drops_numbers_and_one_letter_words():
    tokens = tokenize("2026 12 한 번 충전, 1,468.95km 달린 넥쏘")
    assert "넥쏘" in tokens and "충전" in tokens
    assert "2026" not in tokens and "한" not in tokens


def test_common_terms_count_each_title_once_and_skip_the_query():
    terms = dict(common_terms(TITLES, queries=["넥쏘 주행거리"], min_docs=3))
    assert terms["기네스"] == 3   # titles 1, 3, 4 (not the one that only says 달린)
    assert "공인" in terms and terms["공인"] == 3
    assert "넥쏘" not in terms and "주행거리" not in terms   # the reader typed these already


def test_common_terms_sorted_by_how_many_titles_share_them():
    ranked = common_terms(TITLES, queries=["넥쏘"], min_docs=2)
    counts = [n for _, n in ranked]
    assert counts == sorted(counts, reverse=True)


def test_heading_terms_exclude_query_words():
    terms = heading_terms(["주행거리 정보", "주행거리 차이 원인", "구매 시 참고사항"], queries=["넥쏘 주행거리"])
    assert terms[:3] == ["정보", "차이", "원인"]
    assert "주행거리" not in terms
