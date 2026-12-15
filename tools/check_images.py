"""Capture blog images and check them against guides/image-guide.md 6-4.

Usage: python tools/check_images.py "output/.../images/src/*.html"
The glob is expanded here (PowerShell does not expand it). PNGs go to the
folder above src/ (images/) unless --out says otherwise; --out must stay inside
the post folder, which catches Git Bash paths like /c/Users that Windows
Python turns into C:\\c\\Users.
thumbnail.html is captured at 1080x1080, every other file at 1080x1350.
Body images must show a category tag ("AI · ...") and a source line ("출처 ...").
For each file: wait for Pretendard, check the page fits the frame, check
that every visible text run and every element marked data-content stays
inside the 72px margin, that no text is smaller than 28px, and that the
`moneyindex` watermark (element with data-watermark) sits in the bottom-right
corner of the safe area without touching other text. The PNG is
written either way; the exit code is 1 when any image has a problem.
"""
import argparse
import glob
import json
import re
import sys
from pathlib import Path
from typing import NamedTuple

from build_upload import CATEGORIES, LEGACY_CATEGORIES

WIDTH = 1080
THUMB_HEIGHT = 1080
BODY_HEIGHT = 1350
MARGIN = 72
MIN_FONT_PX = 28
SCALE = 2
TOLERANCE = 1.0
WATERMARK_TEXT = "moneyindex"
WATERMARK_CORNER = 40  # how far from the safe-area corner the watermark may sit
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

WATERMARK_JS = """
() => {
  const el = document.querySelector('[data-watermark]');
  if (!el) return null;
  const r = el.getBoundingClientRect();
  return {text: el.textContent.trim(), font: parseFloat(getComputedStyle(el).fontSize),
    left: r.left, top: r.top, right: r.right, bottom: r.bottom};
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


def watermark_problems(mark: dict | None, items: list[dict], height: int) -> list[str]:
    """Messages when the moneyindex watermark is missing, misplaced or overlaps text."""
    if mark is None:
        return [f"워터마크 없음: data-watermark 요소에 '{WATERMARK_TEXT}'를 오른쪽 아래에 넣는다"]
    problems = []
    if mark["text"].lower() != WATERMARK_TEXT:
        problems.append(f"워터마크 글자가 '{WATERMARK_TEXT}'가 아니다: '{mark['text']}'")
    safe = safe_box(height)
    if mark["right"] < safe.right - WATERMARK_CORNER or mark["bottom"] < safe.bottom - WATERMARK_CORNER:
        problems.append("워터마크가 오른쪽 아래 모서리(72px 여백 안쪽)에 있지 않다")
    for it in items:
        apart = (it["right"] <= mark["left"] or it["left"] >= mark["right"]
                 or it["bottom"] <= mark["top"] or it["top"] >= mark["bottom"])
        if not apart:
            problems.append(f"워터마크가 '{it['label']}'와 겹친다")
    return problems


_ALL_NAMES = set(CATEGORIES) | set(LEGACY_CATEGORIES)  # 옛 이름 태그가 든 이미지도 다시 검사할 수 있게 둔다
_TAG_NAMES = sorted(_ALL_NAMES | {c.replace(" / ", "·") for c in _ALL_NAMES}, key=len, reverse=True)
CATEGORY_TAG_RE = re.compile(r"^(?:" + "|".join(re.escape(c) for c in _TAG_NAMES) + r")\s*·")
SOURCE_LINE_RE = re.compile(r"^출처")


def meta_problems(items: list[dict], is_thumbnail: bool) -> list[str]:
    """Body images are cut into short-form scenes, so each one carries its category tag
    and a source line (image-guide 6장)."""
    if is_thumbnail:
        return []
    labels = [it["label"] for it in items if it.get("font") is not None]
    problems = []
    if not any(CATEGORY_TAG_RE.match(text) for text in labels):
        problems.append("카테고리 태그 없음: 맨 위에 '카테고리 · 섹션 이름'(예: 'AI · 요금제')을 넣는다")
    if not any(SOURCE_LINE_RE.match(text) for text in labels):
        problems.append("출처 줄 없음: 맨 아래에 '출처 기관명 (YYYY-MM-DD)'를 넣는다")
    return problems


def expand_html_args(args: list[str]) -> list[Path]:
    """Expand *.html here, because PowerShell passes the pattern through unexpanded."""
    paths: list[Path] = []
    for arg in args:
        matches = sorted(glob.glob(arg)) if glob.has_magic(arg) else [arg]
        if not matches:
            # 폴더 이름의 [대출·정책] 같은 대괄호는 glob 문자로 읽힌다. 폴더 부분을 이스케이프해 다시 찾는다.
            folder, _, name = arg.replace("\\", "/").rpartition("/")
            matches = sorted(glob.glob(f"{glob.escape(folder)}/{name}")) if folder else []
        paths += [Path(m) for m in matches]
    return paths


def resolve_out(htmls: list[Path], out: Path | None) -> Path:
    """Default: the folder above src/. A given --out must stay inside the post folder."""
    first = htmls[0].resolve()
    images = first.parent.parent if first.parent.name == "src" else first.parent
    if out is None:
        return images
    target = out.resolve()
    post = images.parent
    if target != post and post not in target.parents:
        raise ValueError(f"--out {target}가 글 폴더({post}) 밖이다. Windows 경로(C:/Users/...)나 상대 경로를 쓴다")
    return target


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
        items = page.evaluate(COLLECT_JS)
        problems += layout_problems(items, safe_box(height))
        mark = page.evaluate(WATERMARK_JS)
        others = [it for it in items if not (mark and it["font"] is not None
                  and it["left"] >= mark["left"] - 1 and it["right"] <= mark["right"] + 1
                  and it["top"] >= mark["top"] - 1 and it["bottom"] <= mark["bottom"] + 1)]
        problems += watermark_problems(mark, others, height)
        problems += meta_problems(items, is_thumbnail=html.stem == "thumbnail")
        png = out_dir / f"{html.stem}.png"
        page.screenshot(path=str(png), clip={"x": 0, "y": 0, "width": WIDTH, "height": height})
    finally:
        page.close()
    return {"file": html.name, "png": str(png), "size": f"{WIDTH}x{height}",
            "ok": not problems, "problems": problems}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("html", nargs="+", help="HTML 파일 또는 images/src/*.html 패턴")
    parser.add_argument("--out", type=Path, default=None, help="기본값: src/ 위 폴더(images/)")
    args = parser.parse_args()
    htmls = expand_html_args(args.html)
    missing = [str(p) for p in htmls if not p.is_file()]
    if not htmls or missing:
        print(f"없는 파일: {', '.join(missing) or ' '.join(args.html)}", file=sys.stderr)
        return 2
    try:
        out = resolve_out(htmls, args.out)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    out.mkdir(parents=True, exist_ok=True)

    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = launch(p)
        try:
            results = [capture(browser, html, out) for html in sorted(htmls)]
        finally:
            browser.close()
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False, indent=1))
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
