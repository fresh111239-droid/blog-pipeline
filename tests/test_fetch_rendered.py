import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from fetch_rendered import (  # noqa: E402
    base_domain, find_snippets, keep_response, normalize_text, pretty_json)


def test_normalize_text_collapses_whitespace():
    assert normalize_text("  보금자리론\n\n 금리\t5.0% ") == "보금자리론 금리 5.0%"


def test_base_domain_handles_korean_public_suffixes():
    assert base_domain("bank.hf.go.kr") == "hf.go.kr"
    assert base_domain("www.fsc.go.kr") == "fsc.go.kr"
    assert base_domain("news.example.co.kr") == "example.co.kr"
    assert base_domain("home.treasury.gov") == "treasury.gov"


def test_keep_response_only_same_site_data_requests():
    page = "https://bank.hf.go.kr/"
    assert keep_response("https://bank.hf.go.kr/ns/cc/selBoGuemRateNot", "fetch", page)
    assert keep_response("https://api.hf.go.kr/x", "xhr", page)
    assert not keep_response("https://bank.hf.go.kr/app.js", "script", page)
    assert not keep_response("https://www.google-analytics.com/g/collect", "fetch", page)


def test_find_snippets_returns_context_around_matches():
    text = "안내 보금자리론 최저 4.0% 기타 내용 보금자리론 한도 3.6억"
    hits = find_snippets(text, "보금자리론", width=6)
    assert len(hits) == 2
    assert "최저 4.0%" in hits[0]


def test_find_snippets_caps_count():
    assert len(find_snippets("a " * 50, "a", width=1, limit=5)) == 5


def test_pretty_json_formats_json_and_rejects_html():
    assert pretty_json('{"a":"5.0"}') == '{\n  "a": "5.0"\n}'
    assert pretty_json("<html></html>") is None
