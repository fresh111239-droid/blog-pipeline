import io
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import news_photo  # noqa: E402


def jpeg(width: int, height: int = 600) -> bytes:
    buffer = io.BytesIO()
    noise = Image.effect_noise((width, height), 80).convert("RGB")
    noise.save(buffer, "JPEG", quality=95)
    return buffer.getvalue()


def test_parse_article_reads_og_image_in_either_attribute_order():
    page = '<meta content="/a.jpg" property="og:image"><meta property="og:site_name" content="연합뉴스">'
    info = news_photo.parse_article(page, "https://x.kr/n/1")
    assert info["image"] == "https://x.kr/a.jpg"
    assert info["outlet"] == "연합뉴스"


def test_parse_article_falls_back_to_twitter_image():
    info = news_photo.parse_article('<meta name="twitter:image" content="https://x.kr/t.png">', "https://x.kr/n")
    assert info["image"] == "https://x.kr/t.png"


def test_check_photo_rejects_small_and_broken_files():
    assert news_photo.check_photo(b"not an image")[2]
    assert any("작다" in p for p in news_photo.check_photo(jpeg(300))[2])
    assert news_photo.check_photo(jpeg(1200))[2] == []


def test_run_saves_photo_and_records_source(tmp_path, monkeypatch):
    photo = jpeg(1200)
    page = '<meta property="og:image" content="https://img.x.kr/p.jpg"><meta property="og:site_name" content="테스트일보">'.encode()

    def fake_get(url, referer="", limit=0):
        return page if url.endswith("/n/1") else photo

    monkeypatch.setattr(news_photo, "_get", fake_get)
    out = tmp_path / "images" / "ext"
    result = news_photo.run("https://x.kr/n/1", out, "news-1")
    assert result["ok"] and result["credit"] == "사진 테스트일보"
    assert (out / "news-1.jpg").exists()
    sources = (tmp_path / "images" / "ext-sources.md").read_text(encoding="utf-8")
    assert "news-1.jpg" in sources and "https://x.kr/n/1" in sources and "테스트일보" in sources


def test_run_reports_missing_og_image(tmp_path, monkeypatch):
    monkeypatch.setattr(news_photo, "_get", lambda *a, **k: b"<html></html>")
    result = news_photo.run("https://x.kr/n/2", tmp_path / "ext", "news-2")
    assert not result["ok"] and "og:image" in result["problems"][0]
    assert not (tmp_path / "ext-sources.md").exists()


def test_outlet_name_drops_the_site_slogan():
    page = '<meta property="og:site_name" content="오토뷰 | 자동차 구입 교과서">'
    assert news_photo.parse_article(page, "https://x.kr/n")["outlet"] == "오토뷰"


def test_failed_try_is_recorded(tmp_path, monkeypatch):
    monkeypatch.setattr(news_photo, "_get", lambda *a, **k: b"<html></html>")
    out = tmp_path / "images" / "ext"
    assert not news_photo.run("https://x.kr/n/3", out, "news-1")["ok"]
    log = (tmp_path / "images" / "photo-tries.md").read_text(encoding="utf-8")
    assert "https://x.kr/n/3" in log and "og:image" in log
