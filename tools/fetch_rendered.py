"""자바스크립트로 내용을 채우는 페이지를 실제 브라우저로 열어 읽는다.

WebFetch는 스크립트를 실행하지 않아 이런 페이지에서 빈 틀({{item.nm}} 같은 것)만 본다.
이 도구는 Chromium으로 페이지를 열고, 화면에 보이는 글과 페이지가 같은 사이트에
요청한 데이터(xhr/fetch 응답)를 JSON으로 출력한다. 오케스트레이터가 관문 R에서 쓴다.

사용: python tools/fetch_rendered.py URL [URL ...] [--grep 보금자리론] [--max-chars 4000]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

PREINSTALLED_CHROMIUM = Path("/opt/pw-browsers/chromium")
DATA_TYPES = ("xhr", "fetch")
SECOND_LEVEL = ("go", "co", "or", "ac", "re", "ne", "pe", "mil")
NAV_TIMEOUT_MS = 40000
SETTLE_MS = 2000
FALLBACK_TIMEOUT_MS = 15000
FALLBACK_SETTLE_MS = 3000
MAX_BODY_CHARS = 6000
MAX_RESPONSES = 20


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def base_domain(host: str) -> str:
    """bank.hf.go.kr -> hf.go.kr, home.treasury.gov -> treasury.gov"""
    parts = host.lower().split(".")
    if len(parts) >= 3 and parts[-2] in SECOND_LEVEL and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def keep_response(url: str, resource_type: str, page_url: str) -> bool:
    if resource_type not in DATA_TYPES:
        return False
    host = urlparse(url).hostname or ""
    return base_domain(host) == base_domain(urlparse(page_url).hostname or "")


def find_snippets(text: str, pattern: str, width: int = 80, limit: int = 20) -> list[str]:
    hits = []
    for m in re.finditer(re.escape(pattern), text):
        hits.append(text[max(0, m.start() - width):m.end() + width])
        if len(hits) >= limit:
            break
    return hits


def pretty_json(body: str) -> str | None:
    try:
        return json.dumps(json.loads(body), ensure_ascii=False, indent=2)
    except (ValueError, TypeError):
        return None


def launch(playwright):
    if PREINSTALLED_CHROMIUM.exists():
        return playwright.chromium.launch(executable_path=str(PREINSTALLED_CHROMIUM))
    return playwright.chromium.launch()


def read_page(page, url: str, grep: str | None, max_chars: int) -> dict:
    captured: list[dict] = []

    def on_response(resp):
        if len(captured) < MAX_RESPONSES and keep_response(resp.url, resp.request.resource_type, url):
            captured.append({"resp": resp})

    page.on("response", on_response)
    try:
        try:
            page.goto(url, wait_until="networkidle", timeout=NAV_TIMEOUT_MS)
        except PlaywrightTimeoutError:
            # 광고·분석 스크립트가 계속 요청을 보내 networkidle에 닿지 않는 페이지(예: 닌텐도 코리아).
            # 문서 자체는 열렸으면 그 상태로 읽는다.
            page.wait_for_load_state("domcontentloaded", timeout=FALLBACK_TIMEOUT_MS)
            page.wait_for_timeout(FALLBACK_SETTLE_MS)
        page.wait_for_timeout(SETTLE_MS)
        text = normalize_text(page.inner_text("body"))
    except Exception as exc:  # noqa: BLE001 - 페이지마다 실패 이유를 그대로 보고한다
        page.remove_listener("response", on_response)
        return {"url": url, "ok": False, "error": str(exc)}
    page.remove_listener("response", on_response)

    data = []
    for item in captured:
        resp = item["resp"]
        try:
            body = resp.text()
        except Exception as exc:  # noqa: BLE001
            body = f"(본문을 읽지 못함: {exc})"
        formatted = pretty_json(body)
        if formatted is None:
            continue  # JSON이 아닌 응답(HTML 조각 등)은 건너뛴다
        data.append({
            "url": resp.url,
            "method": resp.request.method,
            "post_data": resp.request.post_data,
            "status": resp.status,
            "json": formatted[:MAX_BODY_CHARS],
        })
    return {
        "url": url,
        "final_url": page.url,
        "ok": True,
        "text_chars": len(text),
        "text": text[:max_chars],
        "matches": find_snippets(text, grep) if grep else [],
        "data": data,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("urls", nargs="+")
    parser.add_argument("--grep", help="화면 글에서 이 문자열 주변을 뽑는다")
    parser.add_argument("--max-chars", type=int, default=4000)
    args = parser.parse_args()

    from playwright.sync_api import sync_playwright

    results = []
    with sync_playwright() as p:
        browser = launch(p)
        for url in args.urls:
            page = browser.new_page()
            results.append(read_page(page, url, args.grep, args.max_chars))
            page.close()
        browser.close()

    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
