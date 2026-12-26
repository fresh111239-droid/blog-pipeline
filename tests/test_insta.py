import json
import sys
from datetime import datetime
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from insta_pack import MORE_LINE, build_caption, pack_day, parse_final, post_category  # noqa: E402
from insta_publish import KST, PublishError, how_many, image_url, pending, publish_post, run  # noqa: E402



@pytest.fixture(autouse=True)
def no_label_read(monkeypatch):
    """Tests never reach Instagram: the AI-label read-back after a post is stubbed."""
    import insta_publish
    monkeypatch.setattr(insta_publish, "ai_label_on", lambda media_id: True)


FINAL = """# 미국 CPI 발표, 1월 13일 밤 10시 30분

12월 미국 CPI는 **1월 13일**에 나온다.

① 12월분 CPI: 2027년 1월 13일
② 11월분 CPI: 전월 대비 -0.1%

▍1. 발표일

![발표 일정 카드](./images/body-1.png)

![뉴스 사진 장면](./images/body-2.png)

[지난 글](https://blog.naver.com/econote-333/1)

참고 출처
- [BLS](https://www.bls.gov/)

#CPI #미국CPI #발표일

※ 일부 이미지는 AI를 활용한 연출 이미지로, 실제와 다를 수 있습니다.
문제 소지가 있는 경우 비밀댓글로 알려 주시면 확인 후 삭제 및 수정 조치하겠습니다.
"""


def make_day(tmp_path: Path) -> Path:
    day = tmp_path / "2026-12-24"
    post = day / "최우선 글감" / "[해외경제] 미국CPI"
    (post / "images" / "src").mkdir(parents=True)
    (post / "final.md").write_text(FINAL, encoding="utf-8")
    Image.new("RGB", (1080, 1080), "navy").save(post / "images" / "thumbnail.png")
    Image.new("RGB", (1080, 1350), "white").save(post / "images" / "body-1.png")
    Image.new("RGB", (1080, 1350), "gray").save(post / "images" / "body-2.png")
    (post / "images" / "src" / "body-1.html").write_text("<div>card</div>", encoding="utf-8")
    (post / "images" / "src" / "body-2.html").write_text('<img src="../ext/news-1.jpg">', encoding="utf-8")
    return day


def test_pack_day_builds_4x5_slides_without_news_photos(tmp_path):
    day = make_day(tmp_path)
    manifest = pack_day(day, tmp_path / "out")
    post = manifest["posts"][0]
    assert post["category"] == "해외경제" and post["blog"] == "moneyindex"
    assert [s["file"] for s in post["images"]] == ["01/01.jpg", "01/02.jpg"]  # body-2 is a news photo
    for slide in post["images"]:
        with Image.open(tmp_path / "out" / "2026-12-24" / slide["file"]) as img:
            assert img.size == (1080, 1350) and img.format == "JPEG"
    saved = json.loads((tmp_path / "out" / "2026-12-24" / "manifest.json").read_text(encoding="utf-8"))
    assert saved["date"] == "2026-12-24" and len(saved["posts"]) == 1


def test_caption_has_summary_notice_and_tags_but_no_markdown():
    caption = build_caption(parse_final(FINAL))
    assert caption.startswith("미국 CPI 발표, 1월 13일 밤 10시 30분\n\n① 12월분 CPI")
    assert MORE_LINE in caption and "※ 일부 이미지는 AI" in caption
    assert caption.endswith("#CPI #미국CPI #발표일")
    assert "**" not in caption and "](" not in caption and "참고 출처" not in caption


def test_long_caption_keeps_hashtags():
    info = parse_final(FINAL)
    info["summary"] = ["가" * 3000]
    caption = build_caption(info)
    assert len(caption) <= 2200 and caption.endswith("#CPI #미국CPI #발표일")


def test_post_category_reads_folder_names():
    assert post_category(Path("[대출·정책] 청년 버팀목")) == "대출 / 정책"
    assert post_category(Path("[자동차] EV3")) == "자동차"


def manifest_file(tmp_path: Path, n: int = 3) -> Path:
    day = tmp_path / "2026-12-24"
    day.mkdir()
    posts = [{"id": f"{i:02d}", "title": f"글 {i}", "caption": "c",
              "images": [{"file": f"{i:02d}/01.jpg", "alt": "a"}, {"file": f"{i:02d}/02.jpg", "alt": "b"}]}
             for i in range(1, n + 1)]
    path = day / "manifest.json"
    path.write_text(json.dumps({"date": "2026-12-24", "posts": posts}), encoding="utf-8")
    return path


def test_spreads_posts_over_the_day():
    assert how_many(6, datetime(2026, 12, 24, 9, 5, tzinfo=KST)) == 1
    assert how_many(5, datetime(2026, 12, 24, 13, 5, tzinfo=KST)) == 2  # 13·15·17·19 left
    assert how_many(3, datetime(2026, 12, 24, 19, 30, tzinfo=KST)) == 3
    assert how_many(0, datetime(2026, 12, 24, 9, 5, tzinfo=KST)) == 0


def test_run_posts_once_and_records_state(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/repo")
    monkeypatch.setenv("IG_USER_ID", "1")
    monkeypatch.setenv("IG_ACCESS_TOKEN", "t")
    path = manifest_file(tmp_path)
    seen = []

    def poster(post, urls, user, token):
        seen.append(urls)
        return f"m{post['id']}"

    late = datetime(2026, 12, 24, 19, 5, tzinfo=KST)
    report = run(path, "abc", False, late, poster)
    assert [d["id"] for d in report["done"]] == ["01", "02", "03"]
    assert seen[0][0] == "https://raw.githubusercontent.com/owner/repo/abc/2026-12-24/01/01.jpg"
    assert report["done"][0]["ai_label"] is True
    assert run(path, "abc", False, late, poster)["done"] == []  # already posted


def test_failed_post_is_retried_once_then_skipped(tmp_path, monkeypatch):
    monkeypatch.setenv("IG_USER_ID", "1")
    monkeypatch.setenv("IG_ACCESS_TOKEN", "t")
    path = manifest_file(tmp_path, 1)

    def broken(post, urls, user, token):
        raise PublishError("HTTP 400")

    late = datetime(2026, 12, 24, 19, 5, tzinfo=KST)
    assert run(path, "abc", False, late, broken)["errors"]
    assert run(path, "abc", False, late, broken)["errors"]
    state = json.loads(path.with_name("posted.json").read_text(encoding="utf-8"))
    assert pending(json.loads(path.read_text(encoding="utf-8")), state) == []


def test_dry_run_calls_nothing_and_writes_nothing(tmp_path):
    path = manifest_file(tmp_path, 2)

    def never(*args):
        raise AssertionError("must not post in a dry run")

    report = run(path, "abc", True, datetime(2026, 12, 24, 19, 5, tzinfo=KST), never)
    assert len(report["done"]) == 2 and not path.with_name("posted.json").exists()


def test_publish_post_builds_a_carousel(monkeypatch):
    import insta_publish
    calls = []

    def fake_call(method, url, token, data=None):
        calls.append((method, url.rsplit("/", 1)[-1], data))
        if "status_code" in url:
            return {"status_code": "FINISHED"}
        return {"id": f"c{len(calls)}"}

    monkeypatch.setattr(insta_publish, "call", fake_call)
    post = {"caption": "cap", "images": [{"alt": "a"}, {"alt": "b"}]}
    media_id = publish_post(post, ["u1", "u2"], "99", "t", sleep=lambda s: None)
    posts = [c for c in calls if c[0] == "POST"]
    assert posts[0][2]["is_carousel_item"] == "true" and posts[0][2]["image_url"] == "u1"
    assert posts[2][2]["media_type"] == "CAROUSEL" and posts[2][2]["caption"] == "cap"
    assert posts[3][1] == "media_publish" and media_id.startswith("c")
    # AI label (2026-12-26): on the carousel container only, never on the children
    assert posts[2][2]["is_ai_generated"] == "true"
    assert all("is_ai_generated" not in p[2] for p in posts[:2])


def test_single_image_post_carries_the_ai_label(monkeypatch):
    import insta_publish
    calls = []

    def fake_call(method, url, token, data=None):
        calls.append((method, url.rsplit("/", 1)[-1], data))
        return {"status_code": "FINISHED"} if "status_code" in url else {"id": "c1"}

    monkeypatch.setattr(insta_publish, "call", fake_call)
    publish_post({"caption": "cap", "images": [{"alt": "a"}]}, ["u1"], "99", "t", sleep=lambda s: None)
    assert calls[0][2]["is_ai_generated"] == "true" and calls[0][2]["image_url"] == "u1"


def test_image_url_quotes_path():
    assert image_url("o/r", "s", "2026-12-24", "01/01.jpg").endswith("/o/r/s/2026-12-24/01/01.jpg")


def test_check_account_reads_name_and_quota(monkeypatch):
    import insta_publish

    def fake_call(method, url, token, data=None):
        assert method == "GET"
        if "content_publishing_limit" in url:
            return {"data": [{"quota_usage": 1, "config": {"quota_total": 100}}]}
        return {"username": "acct", "id": "9"}

    monkeypatch.setattr(insta_publish, "call", fake_call)
    result = insta_publish.check_account("9", "t")
    assert result["username"] == "acct" and result["quota_usage"] == 1 and result["quota_total"] == 100


def test_without_src_photo_slides_in_posts_with_ext_are_left_out(tmp_path):
    import random
    from insta_pack import uses_news_photo
    images = tmp_path / "images"
    (images / "ext").mkdir(parents=True)
    (images / "ext" / "news-1.jpg").write_bytes(b"x")
    Image.new("RGB", (1080, 1350), "white").save(images / "body-1.png")
    rnd = random.Random(1)
    noisy = Image.new("RGB", (270, 338))
    noisy.putdata([(rnd.randrange(256), rnd.randrange(256), rnd.randrange(256)) for _ in range(270 * 338)])
    noisy.resize((1080, 1350)).save(images / "body-2.png")
    assert not uses_news_photo(images, "./images/body-1.png")
    assert uses_news_photo(images, "./images/body-2.png")
    (images / "ext" / "news-1.jpg").unlink()
    assert not uses_news_photo(images, "./images/body-2.png")  # no outside photos in this post


def test_count_overrides_the_slots(tmp_path):
    path = manifest_file(tmp_path, 6)
    report = run(path, "abc", True, datetime(2026, 12, 24, 9, 5, tzinfo=KST), None, count=6)
    assert len(report["done"]) == 6


def test_rate_limit_stops_the_run_and_is_not_an_attempt(tmp_path, monkeypatch):
    monkeypatch.setenv("IG_USER_ID", "1")
    monkeypatch.setenv("IG_ACCESS_TOKEN", "t")
    path = manifest_file(tmp_path, 3)
    calls = []

    def limited(post, urls, user, token):
        calls.append(post["id"])
        raise PublishError('HTTP 403: {"error":{"message":"Application request limit reached","code":4,"type":"x"}}')

    late = datetime(2026, 12, 24, 19, 5, tzinfo=KST)
    report = run(path, "abc", False, late, limited)
    assert calls == ["01"] and "stopped" in report
    state = json.loads(path.with_name("posted.json").read_text(encoding="utf-8"))
    assert state["failed"]["01"]["attempts"] == 0
    assert len(pending(json.loads(path.read_text(encoding="utf-8")), state)) == 3


def test_pending_flag_counts_what_still_waits(tmp_path, monkeypatch, capsys):
    import insta_publish
    path = manifest_file(tmp_path, 3)
    path.with_name("posted.json").write_text(json.dumps({"posted": {"01": {}}, "failed": {}}), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["insta_publish.py", str(path), "--pending"])
    assert insta_publish.main() == 0
    assert capsys.readouterr().out.strip() == "2"


def test_min_gap_waits_after_a_recent_post(tmp_path, monkeypatch):
    # 2026-12-25: hourly runs post one at a time, never within 55 min of the latest post
    from datetime import timedelta
    monkeypatch.setenv("IG_USER_ID", "1")
    monkeypatch.setenv("IG_ACCESS_TOKEN", "t")
    path = manifest_file(tmp_path, 3)
    now = datetime(2026, 12, 25, 11, 23, tzinfo=KST)
    posted = []

    def poster(post, urls, user, token):
        posted.append(post["id"])
        return "m" + post["id"]

    recent = run(path, "abc", False, now, poster, count=1, min_gap=55,
                 last_post=lambda u, t: now - timedelta(minutes=30))
    assert posted == [] and "waiting" in recent
    assert not path.with_name("posted.json").exists()
    later = run(path, "abc", False, now, poster, count=1, min_gap=55,
                last_post=lambda u, t: now - timedelta(minutes=70))
    assert posted == ["01"] and "waiting" not in later
    run(path, "abc", False, now, poster, count=1, min_gap=55, last_post=lambda u, t: None)
    assert posted == ["01", "02"]


def test_min_gap_fails_safe_when_the_latest_post_cannot_be_read(tmp_path, monkeypatch):
    monkeypatch.setenv("IG_USER_ID", "1")
    monkeypatch.setenv("IG_ACCESS_TOKEN", "t")
    path = manifest_file(tmp_path, 1)

    def broken(u, t):
        raise PublishError("HTTP 500")

    report = run(path, "abc", False, datetime(2026, 12, 25, 11, 23, tzinfo=KST), None,
                 count=1, min_gap=55, last_post=broken)
    assert "waiting" in report and report["done"] == []
    # dry runs never ask Instagram
    dry = run(path, "abc", True, datetime(2026, 12, 25, 11, 23, tzinfo=KST), None,
              count=1, min_gap=55, last_post=broken)
    assert len(dry["done"]) == 1
