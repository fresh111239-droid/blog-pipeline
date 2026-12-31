import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from blog_index import blog_for, category_key, category_posts, parse_rss, refresh, related_posts  # noqa: E402

RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>그게 좀 궁금해서</title>
<item><author>justcurious333</author><category><![CDATA[자동차]]></category>
<title><![CDATA[넥쏘 수소 1회 충전 1,468.95km 기록, 시즈오카에서 가고시마까지 공공도로 주행]]></title>
<link><![CDATA[https://blog.naver.com/justcurious333/224514000001?fromRss=true&trackingCode=rss]]></link>
<guid>https://blog.naver.com/justcurious333/224514000001</guid>
<description><![CDATA[현대차그룹이 <b>11월</b> 기록을 공개했다. <img src="https://x/y.png" />]]></description>
<pubDate>Sat, 12 Dec 2026 09:10:00 +0900</pubDate>
<tag><![CDATA[넥쏘,수소차,기네스,주행거리,현대차그룹]]></tag></item>
<item><author>justcurious333</author><category><![CDATA[게임]]></category>
<title><![CDATA[더스크블러즈 출시일 2027년 3월 18일, 미국 가격 $69.99]]></title>
<guid>https://blog.naver.com/justcurious333/224514000002</guid>
<description><![CDATA[닌텐도가 발표했다.]]></description>
<pubDate>Fri, 11 Dec 2026 22:00:00 +0900</pubDate>
<tag><![CDATA[더스크블러즈,스위치2,닌텐도,출시일]]></tag></item>
</channel></rss>"""


def test_parse_rss_reads_fields_and_cleans_urls():
    posts = parse_rss(RSS)
    assert len(posts) == 2
    first = posts[0]
    assert first["url"] == "https://blog.naver.com/justcurious333/224514000001"   # no tracking query
    assert first["category"] == "자동차" and first["tags"][:2] == ["넥쏘", "수소차"]
    assert first["published"].startswith("2026-12-12T09:10:00")
    assert first["summary"] == "현대차그룹이 11월 기록을 공개했다."          # tags and images stripped


def test_blog_is_chosen_by_category():
    assert blog_for("해외경제") == "moneyindex" and blog_for("해외주식") == "moneyindex"
    assert blog_for("대출 / 정책") == "moneyindex"
    assert blog_for("게임") == "그게 좀 궁금해서" and blog_for("건강") == "그게 좀 궁금해서"


def test_related_needs_two_shared_words():
    posts = parse_rss(RSS)
    found = related_posts(posts, ["넥쏘", "주행거리", "충전소"], category="자동차")
    assert [f["url"].rsplit("/", 1)[1] for f in found] == ["224514000001"]
    assert related_posts(posts, ["넥쏘"], category="자동차") == []           # one shared word is not enough
    assert related_posts(posts, ["EV5", "전기차", "보조금"], category="자동차") == []


def test_related_skips_excluded_and_limits():
    posts = parse_rss(RSS)
    words = ["넥쏘", "수소차", "닌텐도", "스위치2"]
    assert len(related_posts(posts, words, limit=1)) == 1
    excluded = related_posts(posts, words, exclude=("https://blog.naver.com/justcurious333/224514000001",))
    assert [f["url"].rsplit("/", 1)[1] for f in excluded] == ["224514000002"]


def test_refresh_keeps_cached_posts_when_a_feed_fails(tmp_path):
    cache = tmp_path / "post-index.json"
    refresh(cache, fetch=lambda blog_id: parse_rss(RSS))
    def broken(blog_id):
        raise OSError("offline")
    index = refresh(cache, fetch=broken)
    assert set(index["errors"]) == {"moneyindex", "그게 좀 궁금해서"}
    assert len(index["blogs"]["moneyindex"]["posts"]) == 2           # cached copy survives
    assert json.loads(cache.read_text(encoding="utf-8"))["blogs"]["그게 좀 궁금해서"]["id"] == "justcurious333"


def test_category_fallback_returns_newest_same_category_posts():
    posts = parse_rss(RSS)
    found = category_posts(posts, "자동차", limit=3)
    assert found and all(posts_by_url(posts)[f["url"]]["category"] == "자동차" for f in found)
    dates = [posts_by_url(posts)[f["url"]]["published"] for f in found]
    assert dates == sorted(dates, reverse=True)
    assert len(category_posts(posts, "자동차", limit=1)) == 1
    excluded = category_posts(posts, "자동차", exclude=(found[0]["url"],), limit=3)
    assert found[0]["url"] not in [f["url"] for f in excluded]
    assert category_posts(posts, "건강") == []


def test_category_key_ignores_spacing_and_separators():
    assert category_key("대출 / 정책") == category_key("대출·정책") == category_key("대출/정책")


def posts_by_url(posts):
    return {p["url"]: p for p in posts}


def test_drop_past_schedule_posts():
    # 2026-12-23 사용자 지시: 이미 지난 일정 글은 관련 글로 넣지 않는다
    from datetime import date
    from blog_index import drop_past, title_dates
    posts = [
        {"title": "미국 생산자물가 12월 15일 발표, 10월분은 +0.3%", "url": "a", "published": "2026-12-12T08:00:00+09:00"},
        {"title": "12월 미국 CPI 발표, 2027년 1월 13일 한국시간 밤 10시 30분", "url": "b", "published": "2026-12-21T08:00:00+09:00"},
        {"title": "FOMC 1월 28일 발표 일정", "url": "c", "published": "2026-12-20T08:00:00+09:00"},
        {"title": "미국 11월 소비자물가 0.1% 하락", "url": "d", "published": "2026-12-11T08:00:00+09:00"},
        {"title": "청약 12월 23일 마감", "url": "e", "published": "2026-12-18T08:00:00+09:00"},
        {"title": "겨울 세일 12월 18일 시작·1월 5일 종료", "url": "f", "published": "2026-12-17T08:00:00+09:00"},
        {"title": "공개일 12월 11일·18일·25일 3파트", "url": "g", "published": "2026-12-10T08:00:00+09:00"},
        {"title": "공개일 12월 11일·18일 2파트, 30일 이내 시청", "url": "h", "published": "2026-12-10T08:00:00+09:00"},
    ]
    assert title_dates(posts[2]) == [date(2027, 1, 28)]
    assert title_dates(posts[6]) == [date(2026, 12, 11), date(2026, 12, 18), date(2026, 12, 25)]
    kept = [p["url"] for p in drop_past(posts, date(2026, 12, 23))]
    assert kept == ["b", "c", "d", "e", "f", "g"]


def titled(n, title, tags=()):
    return {"title": title, "url": f"https://blog.naver.com/a/{n}", "category": "게임", "tags": list(tags),
            "published": "2026-12-20T09:00:00+09:00"}


def test_series_groups_posts_on_one_subject():
    from blog_index import series
    posts = [titled(1, "스위치2 나눔 통신"), titled(2, "젤다 스위치2 업그레이드"), titled(3, "스위치2 SD카드 호환"),
             titled(4, "아반떼 가격"), titled(5, "투싼 가격"), titled(6, "EV5 가격")]
    found = series(posts)
    assert [s["term"] for s in found] == ["스위치2"] and len(found[0]["posts"]) == 3  # "가격" fits any subject


def test_same_topic_needs_every_keyword_word():
    from blog_index import same_topic
    posts = [titled(1, "연금저축 IRP 세액공제 한도 900만원"), titled(2, "연말정산 월세 세액공제 조건")]
    assert [p["url"][-1] for p in same_topic(posts, "연금저축 irp 세액공제")] == ["1"]
    assert same_topic(posts, "") == []
