"""Show the finished upload files the way a phone reader sees them (reader agent, "화면 확인").

Usage: python tools/page_shot.py "output/[주제]"

Opens both upload HTML files at phone width, hides the info box on top, cuts the long page into
columns (read left to right) and writes images/_page-naver-N.jpg and images/_page-tistory-N.jpg.
These pictures are for checking only and are not uploaded. Prints JSON with the files written.
"""
import json
import sys
from io import BytesIO
from pathlib import Path

from PIL import Image

from build_upload import NAVER_FILE, TISTORY_FILE
from check_images import launch

WIDTH = 420
SLICE = 1600  # page height per column
COLUMNS = 4
GAP = 12
GAP_COLOR = (120, 130, 150)
PAGES = {"naver": NAVER_FILE, "tistory": TISTORY_FILE}
FONT_CSS = "https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/static/pretendard.min.css"
PHONE_CSS = """.info{display:none!important} body{background:#fff!important}
.paper{margin:0!important;border:0!important;padding:16px!important;max-width:none!important}
*{font-family:Pretendard,'Noto Sans CJK KR','Malgun Gothic',sans-serif!important}"""


def slices(height: int) -> list[tuple[int, int]]:
    """(top, height) of each column."""
    return [(top, min(SLICE, height - top)) for top in range(0, height, SLICE)]


def lay_out(parts: list[Image.Image]) -> list[Image.Image]:
    """Columns side by side, COLUMNS to a sheet."""
    sheets = []
    for i in range(0, len(parts), COLUMNS):
        row = parts[i : i + COLUMNS]
        sheet = Image.new("RGB", (WIDTH * len(row) + GAP * (len(row) - 1), max(p.height for p in row)), GAP_COLOR)
        for n, part in enumerate(row):
            sheet.paste(part, (n * (WIDTH + GAP), 0))
        sheets.append(sheet)
    return sheets


def capture(browser, html: Path) -> list[Image.Image]:
    page = browser.new_page(viewport={"width": WIDTH, "height": SLICE})
    try:
        page.goto(html.resolve().as_uri())
        page.add_style_tag(content=PHONE_CSS)
        try:
            page.add_style_tag(url=FONT_CSS)
        except Exception as exc:  # no CDN: the system font is good enough for a look
            print(f"Pretendard를 받지 못해 시스템 글꼴로 찍는다: {exc}", file=sys.stderr)
        page.evaluate("document.fonts.ready.then(() => true)")
        height = page.evaluate("document.documentElement.scrollHeight")
        parts = []
        for top, part in slices(height):
            scrolled = page.evaluate("y => { scrollTo(0, y); return scrollY; }", top)
            shot = page.screenshot(clip={"x": 0, "y": top - scrolled, "width": WIDTH, "height": part})
            parts.append(Image.open(BytesIO(shot)).convert("RGB"))
        return parts
    finally:
        page.close()


def shoot(folder: Path) -> list[Path]:
    missing = [name for name in PAGES.values() if not (folder / name).is_file()]
    if missing:
        raise FileNotFoundError(f"업로드 파일이 없다: {', '.join(missing)}")
    from playwright.sync_api import sync_playwright

    written = []
    with sync_playwright() as p:
        browser = launch(p)
        try:
            for key, name in PAGES.items():
                for n, sheet in enumerate(lay_out(capture(browser, folder / name)), 1):
                    out = folder / "images" / f"_page-{key}-{n}.jpg"
                    sheet.save(out, "JPEG", quality=80)
                    written.append(out)
        finally:
            browser.close()
    return written


def main() -> int:
    if len(sys.argv) != 2:
        print('usage: python tools/page_shot.py "output/[주제]"', file=sys.stderr)
        return 2
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        files = shoot(Path(sys.argv[1]))
    except FileNotFoundError as exc:
        print(json.dumps({"ok": False, "problems": [str(exc)]}, ensure_ascii=False))
        return 1
    print(json.dumps({"ok": True, "files": [str(f) for f in files]}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
