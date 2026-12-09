"""Capture blog images and check them against guides/image-guide.md 6-4.

Usage: python tools/check_images.py images/src/*.html --out images
thumbnail.html is captured at 1080x1080, every other file at 1080x1350.
For each file: wait for Pretendard, check the page fits the frame, check
that every visible text run and every element marked data-content stays
inside the 72px margin, and that no text is smaller than 28px. The PNG is
written either way; the exit code is 1 when any image has a problem.
"""
import argparse
import json
import sys
from pathlib import Path
from typing import NamedTuple

WIDTH = 1080
THUMB_HEIGHT = 1080
BODY_HEIGHT = 1350
MARGIN = 72
MIN_FONT_PX = 28
SCALE = 2
TOLERANCE = 1.0
PREINSTALLED_CHROMIUM = Path("/opt/pw-browsers/chromium")


class Box(NamedTuple):
    left: float
    top: float
    right: float
    bottom: float


def frame_height(html: Path) -> int:
    return THUMB_HEIGHT if html.stem == "thumbnail" else BODY_HEIGHT


def safe_box(height: int) -> Box:
    return Box(MARGIN, MARGIN, WIDTH - MARGIN, height - MARGIN)


COLLECT_JS = """
() => {
  const items = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    if (!node.textContent.trim()) continue;
    const el = node.parentElement;
    const style = getComputedStyle(el);
    if (style.visibility === 'hidden' || style.display === 'none') continue;
    const range = document.createRange();
    range.selectNodeContents(node);
    for (const r of range.getClientRects()) {
      if (r.width && r.height) items.push({label: node.textContent.trim().slice(0, 20),
        font: parseFloat(style.fontSize), left: r.left, top: r.top, right: r.right, bottom: r.bottom});
    }
  }
  for (const el of document.querySelectorAll('[data-content]')) {
    const r = el.getBoundingClientRect();
    items.push({label: el.getAttribute('data-content') || el.tagName, font: null,
      left: r.left, top: r.top, right: r.right, bottom: r.bottom});
  }
  return items;
}
"""

FONT_JS = """
() => [...document.fonts].some(
  f => f.family.replace(/["']/g, '') === 'Pretendard' && f.status === 'loaded')
"""


def layout_problems(items: list[dict], safe: Box) -> list[str]:
    """Messages for items outside the safe box or with text below MIN_FONT_PX."""
    problems = []
    for it in items:
        if (it["left"] < safe.left - TOLERANCE or it["top"] < safe.top - TOLERANCE
                or it["right"] > safe.right + TOLERANCE
                or it["bottom"] > safe.bottom + TOLERANCE):
            problems.append(
                f"여백 침범: '{it['label']}' "
                f"(x {it['left']:.0f}~{it['right']:.0f}, y {it['top']:.0f}~{it['bottom']:.0f})")
        if it["font"] is not None and it["font"] < MIN_FONT_PX:
            problems.append(f"글자 {it['font']:.0f}px < {MIN_FONT_PX}px: '{it['label']}'")
    return problems


def launch(playwright):
    if PREINSTALLED_CHROMIUM.exists():
        return playwright.chromium.launch(executable_path=str(PREINSTALLED_CHROMIUM))
    return playwright.chromium.launch()


def capture(browser, html: Path, out_dir: Path) -> dict:
    height = frame_height(html)
    page = browser.new_page(viewport={"width": WIDTH, "height": height}, device_scale_factor=SCALE)
    try:
        page.goto(html.resolve().as_uri())
        page.evaluate("document.fonts.ready")
        problems = []
        if not page.evaluate(FONT_JS):
            problems.append("Pretendard가 로드되지 않았다")
        size = page.evaluate(
            "[document.documentElement.scrollWidth, document.documentElement.scrollHeight]")
        if size[0] > WIDTH or size[1] > height:
            problems.append(f"문서 크기 {size[0]}x{size[1]}가 {WIDTH}x{height}를 넘는다. 내용을 줄인다")
        problems += layout_problems(page.evaluate(COLLECT_JS), safe_box(height))
        png = out_dir / f"{html.stem}.png"
        page.screenshot(path=str(png), clip={"x": 0, "y": 0, "width": WIDTH, "height": height})
    finally:
        page.close()
    return {"file": html.name, "png": str(png), "size": f"{WIDTH}x{height}",
            "ok": not problems, "problems": problems}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("html", nargs="+", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    missing = [str(p) for p in args.html if not p.is_file()]
    if missing:
        print(f"없는 파일: {', '.join(missing)}", file=sys.stderr)
        return 2
    args.out.mkdir(parents=True, exist_ok=True)

    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = launch(p)
        try:
            results = [capture(browser, html, args.out) for html in sorted(args.html)]
        finally:
            browser.close()
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False, indent=1))
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
