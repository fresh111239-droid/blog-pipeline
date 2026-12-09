"""Capture Naver Clip frames (1080x1920) and check the safe zone.

Usage: python tools/capture_clip.py images/src/clip-*.html --out images/clip
For each HTML file: wait for Pretendard, collect the boxes of every visible
text run and every element marked data-content (bars, lines), and report
any box outside the safe zone of guides/image-guide.md 6-1. The PNG is
written either way so it can be looked at; the exit code is 1 when any
frame has a problem.
"""
import argparse
import json
import sys
from pathlib import Path
from typing import NamedTuple

WIDTH = 1080
HEIGHT = 1920
SCALE = 2
PREINSTALLED_CHROMIUM = Path("/opt/pw-browsers/chromium")


class Box(NamedTuple):
    left: float
    top: float
    right: float
    bottom: float


SAFE = Box(64, 270, 1016, 1248)
TOLERANCE = 1.0

COLLECT_JS = """
() => {
  const boxes = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    if (!node.textContent.trim()) continue;
    const range = document.createRange();
    range.selectNodeContents(node);
    for (const r of range.getClientRects()) {
      if (r.width && r.height) boxes.push({label: node.textContent.trim().slice(0, 20),
        left: r.left, top: r.top, right: r.right, bottom: r.bottom});
    }
  }
  for (const el of document.querySelectorAll('[data-content]')) {
    const r = el.getBoundingClientRect();
    boxes.push({label: el.getAttribute('data-content') || el.tagName,
      left: r.left, top: r.top, right: r.right, bottom: r.bottom});
  }
  return boxes;
}
"""

FONT_JS = """
() => [...document.fonts].some(
  f => f.family.replace(/["']/g, '') === 'Pretendard' && f.status === 'loaded')
"""


def outside_safe(boxes: list[dict], safe: Box = SAFE) -> list[str]:
    """Return a message for every box that leaves the safe zone."""
    problems = []
    for b in boxes:
        if (b["left"] < safe.left - TOLERANCE or b["top"] < safe.top - TOLERANCE
                or b["right"] > safe.right + TOLERANCE
                or b["bottom"] > safe.bottom + TOLERANCE):
            problems.append(
                f"세이프존 밖: '{b['label']}' "
                f"(x {b['left']:.0f}~{b['right']:.0f}, y {b['top']:.0f}~{b['bottom']:.0f})")
    return problems


def launch(playwright):
    if PREINSTALLED_CHROMIUM.exists():
        return playwright.chromium.launch(executable_path=str(PREINSTALLED_CHROMIUM))
    return playwright.chromium.launch()


def capture(page, html: Path, out_dir: Path) -> dict:
    page.goto(html.resolve().as_uri())
    page.evaluate("document.fonts.ready")
    problems = []
    if not page.evaluate(FONT_JS):
        problems.append("Pretendard가 로드되지 않았다")
    size = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.scrollHeight]")
    if size[0] > WIDTH or size[1] > HEIGHT:
        problems.append(f"문서 크기 {size[0]}x{size[1]}가 {WIDTH}x{HEIGHT}를 넘는다")
    problems += outside_safe(page.evaluate(COLLECT_JS))
    png = out_dir / f"{html.stem}.png"
    page.screenshot(path=str(png), clip={"x": 0, "y": 0, "width": WIDTH, "height": HEIGHT})
    return {"file": html.name, "png": str(png), "ok": not problems, "problems": problems}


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
        page = browser.new_page(viewport={"width": WIDTH, "height": HEIGHT},
                                device_scale_factor=SCALE)
        results = [capture(page, html, args.out) for html in sorted(args.html)]
        browser.close()
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False, indent=1))
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
