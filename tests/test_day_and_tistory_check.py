import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from day_check import check as day_check  # noqa: E402
from rank_check import check as rank_check, interleave, judge_indexed, lead_keyword, pick, rank_of, summary  # noqa: E402
from tistory_check import check as tistory_check, numbers, shared_ratio  # noqa: E402


def post(folder: Path, name: str, form: str | None, body: str = "") -> None:
    (folder / name).mkdir()
    (folder / name / "keywords.json").write_text(json.dumps({"main": name, **({"form": form} if form else {})}), encoding="utf-8")
    if body:
        (folder / name / "draft.md").write_text(f"# {name}\n\n{body}\n\n※ 이 글은 공개된 자료를 정리한 일반 정보다.\n", encoding="utf-8")


def test_day_check_limits_one_form_to_two_posts(tmp_path):
    for i, form in enumerate(["비교형", "비교형", "일정형"]):
        post(tmp_path, f"글{i}", form)
    assert day_check(tmp_path)["ok"]
    post(tmp_path, "글3", "비교형")
    post(tmp_path, "글4", None)
    problems = day_check(tmp_path)["problems"]
    assert any("비교형 3개" in p for p in problems) and any("글4" in p and "form" in p for p in problems)


def test_day_check_finds_a_sentence_used_twice(tmp_path):
    same = "이 계산에는 거래 비용과 환율이 들어 있지 않고 세금도 빠져 있다."
    post(tmp_path, "가", "비교형", same + " 가만의 문장이다.")
    post(tmp_path, "나", "계산형", "나만의 문장이다. " + same)
    problems = day_check(tmp_path)["problems"]
    assert len(problems) == 1 and "거래 비용" in problems[0]  # the closing note is allowed to repeat


def test_day_check_shows_how_each_post_opens(tmp_path):
    post(tmp_path, "가", "비교형", "첫 문장이다. 둘째다.\n\n① 답: 하나다.\n\n▍첫 소제목\n\n본문이다.\n\n▍둘째 소제목")
    assert day_check(tmp_path)["outline"] == ["가 | 첫 문장이다. | 첫 소제목 / 둘째 소제목"]


def test_day_check_empty_folder_is_a_problem(tmp_path):
    assert not day_check(tmp_path)["ok"]


OLD = """# VT 차이, 보수 0.06%

도입이다. VT는 미국 비중이 62.4%인 상장지수펀드이고 보수는 연 0.06%다.

▍1. 보수
1. 첫째: 1만 달러면 연 6달러다.

![표](./images/body-1.png)

참고 출처
- [자료](https://a.com/2099)

#VT
"""


def test_tistory_numbers_images_and_links_must_come_from_the_naver_post():
    new = OLD.replace("0.06%", "0.07%").replace("body-1", "body-9").replace("a.com", "b.com")
    problems = " / ".join(tistory_check(new, OLD)["problems"])
    for word in ("0.07", "body-9", "b.com", "같은 소제목"):
        assert word in problems
    assert numbers(OLD) == {"0.06", "62.4", "1", "6"}  # list numbers and addresses are not facts


def test_tistory_post_needs_its_own_summary():
    with_summary = OLD.replace("▍1. 보수", "① 비중: 62.4%다.\n② 1년 비용: 1만 달러면 6달러다.\n③ 사는 곳: 증권사 앱이다.\n\n▍1. 보수")
    assert any("3줄 요약" in p for p in tistory_check(OLD, OLD)["problems"])
    assert not any("요약" in p for p in tistory_check(with_summary, OLD)["problems"])


def test_tistory_copy_is_caught_and_rewrite_passes():
    assert shared_ratio(OLD, OLD) == 1.0
    rewrite = OLD.replace("VT는 미국 비중이 62.4%인 상장지수펀드이고 보수는 연 0.06%다.",
                          "전 세계 주식에 한 번에 투자하는 VT에서 미국 몫은 62.4%를 차지한다.")
    assert shared_ratio(rewrite, OLD) < shared_ratio(OLD, OLD)
    assert any("제목이 네이버 글과 같다" in p for p in tistory_check(OLD, OLD)["problems"])


def test_rank_check_tells_missing_from_unreadable():
    hit, other = {"post": "11"}, {"post": "22"}
    assert judge_indexed([other, hit], False, "11") is True
    assert judge_indexed([], True, "11") is False and judge_indexed([other], False, "11") is False
    assert judge_indexed([], False, "11") is None
    assert rank_of([other, hit], "11") == 2 and rank_of([other], "11") is None


def test_rank_check_picks_days_and_keyword():
    posts = [{"published": f"2026-12-{d}T14:00:00+09:00"} for d in (31, 29, 24)]
    assert [p["published"][8:10] for p in pick(posts, [2, 7], date(2026, 12, 31))] == ["29", "24"]
    assert lead_keyword("QQQ QQQM 차이, 보수 0.03%p") == "QQQ QQQM 차이"
    assert lead_keyword("1,000만원 세금 계산, 얼마") == "1,000만원 세금 계산"
    assert lead_keyword("후지산 보이 공개일은? 1월 21일") == "후지산 보이 공개일은"
    assert lead_keyword("JP모건 실적발표 한국시간 1월 14일 오후 9시경, 설명회") == "JP모건 실적발표 한국시간"
    assert interleave([[1, 2, 3], ["a"]]) == [1, "a", 2, 3]


def test_rank_check_needs_two_misses_before_saying_missing(monkeypatch):
    import rank_check as module
    row = {"title": "가 나 다, 라", "url": "https://blog.naver.com/a/11", "published": "2026-12-29T09:00:00+09:00"}
    def run(answers):
        replies = iter(answers)
        monkeypatch.setattr(module, "search", lambda page, query: next(replies))
        return rank_check(None, row, "블로그", pause=0)
    hit, other, none = ([{"post": "11"}], False), ([{"post": "22"}], False), ([], True)
    assert run([hit, other])["indexed"] is True            # first query is enough
    assert run([none, hit, other])["indexed"] is True      # quotes find it
    assert run([none, none, other])["indexed"] is False
    assert run([([], False), none, other])["indexed"] is None  # one page unreadable: not "missing"
    ranked = run([none, none, hit, ([{"post": "22"}, {"post": "11"}], False)])
    assert ranked["indexed"] is True and ranked["rank"] == 2 and not ranked["error"]  # the worse of two
    unstable = run([hit, hit, other])
    assert unstable["rank"] is None and unstable["error"]  # a rank seen once is not reported


def test_rank_summary_keeps_failures_apart():
    rows = [{"indexed": True, "rank": 3, "error": None}, {"indexed": False, "rank": None, "error": None},
            {"indexed": None, "rank": None, "error": "timeout"}]
    assert summary(rows) == {"checked": 3, "indexed": 1, "missing": 1, "failed": 1, "top10": 1, "top30": 1}


def test_photo_credit_must_travel_with_the_image():
    old = OLD.replace("body-1.png)", "body-1.png)\n*사진: 한국부동산원, 공공누리 제1유형*")
    assert any("캡션" in p for p in tistory_check(OLD, old)["problems"])
    assert not any("캡션" in p for p in tistory_check(old, old)["problems"])


def test_counting_words_are_not_new_facts():
    assert numbers("VT VXUS 2가지 차이, 3단계") == set()
    assert numbers("12단계 요금 1.2가지") == {"12", "1.2"}


def test_day_check_allows_the_same_photo_credit(tmp_path):
    for name, form in (("가", "비교형"), ("나", "계산형")):
        post(tmp_path, name, form, f"{name} 글이다.\n\n*사진: 한국부동산원 보도자료, 공공누리 제1유형*")
    assert day_check(tmp_path)["ok"]


def test_tistory_checks_voice_and_cover_image_too():
    told = "\n\n".join(["한국 안내는 구독이 끝나면 쓸 수 없다고 적는다."] * 12)
    new = OLD.replace("![표](./images/body-1.png)", "![표](./images/thumbnail.png)\n\n" + told)
    problems = " / ".join(tistory_check(new, OLD)["problems"])
    assert "전달" in problems and "대표 이미지" in problems
