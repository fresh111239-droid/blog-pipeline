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
