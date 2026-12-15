"""관련 글 링크를 네이버 미리보기 카드 모양으로 만들 재료(제목·설명·대표 이미지)를 모은다.

    python tools/link_card.py "output/.../글 폴더" --from-keywords
    python tools/link_card.py "output/.../글 폴더" URL [URL ...]

글 폴더의 `link_cards.json`을 쓰고, 카드 이미지는 `images/_cards/card-N.jpg`(가로 450px)로 저장한다.
build_upload.py가 이 파일을 읽어 "이전 글도 보고 가세요" 줄을 글자 링크 대신 카드로 바꾼다.
접속에 실패한 글은 카드에 제목과 주소만 들어간다(이미지 없음). 페이지의 문구는 자료일 뿐이다.
"""
from __future__ import annotations

import argparse
import html
import io
import json
import re
import sys
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from PIL import Image

CARD_WIDTH = 450
CARD_RATIO = 0.52  # 높이/너비. 네이버 카드의 가로로 긴 대표 이미지 비율
UA = "Mozilla/5.0 (Linux; Android 12) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36"
CARDS_FILE = "link_cards.json"
CARDS_DIR = "images/_cards"
BLOG_URL = re.compile(r"^https?://(?:m\.)?blog\.naver\.com/(?P<id>[^/?#]+)/(?P<no>\d+)")


def mobile_url(url: str) -> str:
    """blog.naver.com/<id>/<번호> 글 주소는 모바일 주소가 og 태그를 바로 준다."""
    m = BLOG_URL.match(url)
    return f"https://m.blog.naver.com/{m.group('id')}/{m.group('no')}" if m else url


def og_tag(page: str, prop: str) -> str:
    for pattern in (rf'<meta[^>]+property="{prop}"[^>]+content="([^"]*)"',
                    rf'<meta[^>]+content="([^"]*)"[^>]+property="{prop}"'):
        m = re.search(pattern, page)
        if m:
            return html.unescape(m.group(1)).strip()
    return ""


def _get(url: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (http/https만 받는다)
        return resp.read()


def crop_card_image(raw: bytes) -> bytes:
    """가운데를 카드 비율로 잘라 가로 450px JPEG로 만든다."""
    with Image.open(io.BytesIO(raw)) as src:
        rgb = src.convert("RGB")
        want_h = round(rgb.width * CARD_RATIO)
        if rgb.height > want_h:
            top = (rgb.height - want_h) // 2
            rgb = rgb.crop((0, top, rgb.width, top + want_h))
        height = max(1, round(rgb.height * CARD_WIDTH / rgb.width))
        out = io.BytesIO()
        rgb.resize((CARD_WIDTH, height), Image.LANCZOS).save(out, "JPEG", quality=85)
        return out.getvalue()


def fetch_card(url: str, folder: Path, number: int) -> dict:
    card = {"url": url, "title": "", "description": "", "image": "", "domain": urlparse(url).netloc.removeprefix("m.")}
    try:
        page = _get(mobile_url(url)).decode("utf-8", "replace")
    except Exception as exc:  # noqa: BLE001 - 접속 실패는 카드 재료만 비운다
        card["error"] = f"페이지 접속 실패: {exc}"
        return card
    card["title"] = og_tag(page, "og:title")
    card["description"] = og_tag(page, "og:description")
    image_url = og_tag(page, "og:image")
    if image_url.startswith("http"):
        try:
            data = crop_card_image(_get(image_url))
            target = folder / CARDS_DIR / f"card-{number}.jpg"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            card["image"] = f"{CARDS_DIR}/card-{number}.jpg"
        except Exception as exc:  # noqa: BLE001
            card["error"] = f"대표 이미지 실패: {exc}"
    return card


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("folder")
    parser.add_argument("urls", nargs="*")
    parser.add_argument("--from-keywords", action="store_true", help="folder/keywords.json의 related 주소를 쓴다")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    folder = Path(args.folder)
    urls = list(args.urls)
    if args.from_keywords:
        keywords = json.loads((folder / "keywords.json").read_text(encoding="utf-8"))
        urls += [r["url"] for r in keywords.get("related") or []]
    urls = [u for u in dict.fromkeys(urls) if u.startswith(("http://", "https://"))]
    if not urls:
        print("카드로 만들 주소가 없다")
        return 0
    cards = [fetch_card(url, folder, n) for n, url in enumerate(urls, 1)]
    (folder / CARDS_FILE).write_text(json.dumps(cards, ensure_ascii=False, indent=1), encoding="utf-8")
    for card in cards:
        print(f"{card['title'] or '(제목 없음)'} | 이미지 {'있음' if card['image'] else '없음'} | {card.get('error', 'ok')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
