import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import keyword_suggest as ks  # noqa: E402

NAVER_RAW = {"query": ["PS 포탈"], "items": [[["ps 포탈", "0"], ["ps 포탈 가격", "0"], ["ps 포탈 클라우드", "0"]]]}
GOOGLE_RAW = ["PS 포탈", ["ps 포탈", "ps 포탈 후기", "ps 포탈 가격"], [], {}]


def test_parse_naver_and_google():
    assert ks.parse_naver(NAVER_RAW) == ["ps 포탈", "ps 포탈 가격", "ps 포탈 클라우드"]
    assert ks.parse_google(GOOGLE_RAW) == ["ps 포탈", "ps 포탈 후기", "ps 포탈 가격"]
    assert ks.parse_naver({"items": []}) == []
    assert ks.parse_google([]) == []


def fake_fetch(url: str):
    if "naver" in url:
        return NAVER_RAW
    if "google" in url:
        return GOOGLE_RAW
    raise AssertionError(url)


def test_collect_records_each_source_and_errors(monkeypatch):
    monkeypatch.setattr(ks, "fetch_json", fake_fetch)
    monkeypatch.setattr(ks.time, "sleep", lambda s: None)
    result = ks.collect(["PS 포탈"])
    assert result["PS 포탈"]["naver"][1] == "ps 포탈 가격"
    assert result["PS 포탈"]["google"][1] == "ps 포탈 후기"

    def broken(url: str):
        raise OSError("blocked")
    monkeypatch.setattr(ks, "fetch_json", broken)
    failed = ks.collect(["PS 포탈"])
    assert failed["PS 포탈"]["naver"] == [] and "blocked" in failed["PS 포탈"]["errors"][0]


def test_write_keeps_existing_choice(tmp_path):
    out = tmp_path / "keywords.json"
    out.write_text(json.dumps({"main": "PS 포탈", "subs": ["가격", "클라우드"]}, ensure_ascii=False), encoding="utf-8")
    ks.write_map(out, ["PS 포탈"], {"PS 포탈": {"naver": ["ps 포탈"], "google": [], "errors": []}}, "2026-12-12")
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["main"] == "PS 포탈" and data["subs"] == ["가격", "클라우드"]
    assert data["fetched"] == "2026-12-12" and data["suggest"]["PS 포탈"]["naver"] == ["ps 포탈"]
    fresh = tmp_path / "new" / "keywords.json"
    ks.write_map(fresh, ["x"], {"x": {"naver": [], "google": [], "errors": []}}, "2026-12-12")
    assert json.loads(fresh.read_text(encoding="utf-8"))["main"] == ""
