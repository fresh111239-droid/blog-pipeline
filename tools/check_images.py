"""Capture blog images and check them against guides/image-guide.md 6-4.

Usage: python tools/check_images.py "output/.../images/src/*.html"
The glob is expanded here (PowerShell does not expand it). PNGs go to the
folder above src/ (images/) unless --out says otherwise; --out must stay inside
the post folder, which catches Git Bash paths like /c/Users that Windows
Python turns into C:\\c\\Users.
thumbnail.html is captured at 1080x1080, every other file at 1080x1350.
Body images must show a category tag ("AI · ..."). Since 2026-12-25 no image carries a
source line or the moneyindex watermark (the user wants clean images; sources and photo
credits go in the post text: the source list and a caption under photo images).
For each file: wait for Pretendard, check the page fits the frame, check
that every visible text run and every element marked data-content stays
inside the 72px margin, that no text is smaller than 28px, that no text ends in
"~합니다"/"~하세요" (the blog writes "~다"), that there is no watermark or source line, and that
nothing touches or covers anything else (image_overlap.py; body images also carry no text on photos).
Korean words are kept whole and wrapped lines are balanced, so a title never ends in one stray word. The PNG is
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
from image_overlap import COLLECT_LAYOUT_JS, overlap_problems, photo_problems

WIDTH = 1080
THUMB_HEIGHT = 1080
BODY_HEIGHT = 1350
MARGIN = 72
MIN_FONT_PX = 28
SCALE = 2
TOLERANCE = 1.0
WATERMARK_TEXT = "moneyindex"
PREINSTALLED_CHROMIUM = Path("/opt/pw-browsers/chromium")


# Set once on body with zero specificity: it is inherited, and the page's own rules (and nowrap, pre) still win.
WRAP_JS = """
() => {
  const style = document.createElement('style');
  style.textContent = ':where(body){word-break:keep-all;overflow-wrap:break-word;text-wrap-style:balance}';
  document.head.prepend(style);
}
"""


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
      if (r.width && r.height) items.push({label: node.textContent.trim().slice(0, 20), text: node.textContent.trim(),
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


def watermark_problems(mark: dict | None, items: list[dict]) -> list[str]:
    """Images carry no watermark any more (2026-12-25 사용자 결정)."""
    problems = []
    if mark is not None:
        problems.append("워터마크를 넣지 않는다: data-watermark 요소를 지운다")
    if any(WATERMARK_TEXT in it["label"].lower() for it in items if it.get("font") is not None):
        problems.append(f"이미지에 '{WATERMARK_TEXT}' 글자를 넣지 않는다")
    return problems


POLITE_RE = re.compile(r"([가-힣])니다(?![가-힣])|(?:세요|예요|에요|해요|있어요|없어요|돼요|여요|줘요|십시오)(?![가-힣])")
FINAL_BIEUP = 17  # index of the ㅂ final consonant: 됩니다, 합니다, but not 아니다


def is_polite(text: str) -> bool:
    return any(m.group(1) is None or (ord(m.group(1)) - 0xAC00) % 28 == FINAL_BIEUP for m in POLITE_RE.finditer(text))


def tone_problems(items: list[dict]) -> list[str]:
    """The blog ends sentences in "~다", so its images do too (2027-01-01)."""
    texts = dict.fromkeys(it.get("text", it["label"]) for it in items if it.get("font") is not None)
    return [f"말투가 다르다: '{t[:40]}' (~다 또는 명사로 끝낸다)" for t in texts if is_polite(t)]


_ALL_NAMES = set(CATEGORIES) | set(LEGACY_CATEGORIES)  # 옛 이름 태그가 든 이미지도 다시 검사할 수 있게 둔다
_TAG_NAMES = sorted(_ALL_NAMES | {c.replace(" / ", "·") for c in _ALL_NAMES}, key=len, reverse=True)
CATEGORY_TAG_RE = re.compile(r"^(?:" + "|".join(re.escape(c) for c in _TAG_NAMES) + r")\s*·")
SOURCE_LINE_RE = re.compile(r"^(?:출처|사진)\s")


def meta_problems(items: list[dict], is_thumbnail: bool) -> list[str]:
    """Body images carry their category tag (image-guide 6장) and no source line:
    sources go in the post text since 2026-12-25."""
    labels = [it["label"] for it in items if it.get("font") is not None]
    problems = []
    if any(SOURCE_LINE_RE.match(text) for text in labels):
        problems.append("출처 줄을 넣지 않는다: '출처 …'·'사진 …' 줄을 지운다(출처는 글의 참고 출처·사진 캡션에 쓴다)")
    if is_thumbnail:
        return problems
    if not any(CATEGORY_TAG_RE.match(text) for text in labels):
        problems.append("카테고리 태그 없음: 맨 위에 '카테고리 · 섹션 이름'(예: 'AI · 요금제')을 넣는다")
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
        page.evaluate(WRAP_JS)
        page.evaluate("document.fonts.ready.then(() => true)")
        problems = []
        if not page.evaluate(FONT_JS):
            problems.append("Pretendard가 로드되지 않았다")
        size = page.evaluate(
            "[document.documentElement.scrollWidth, document.documentElement.scrollHeight]")
        if size[0] > WIDTH or size[1] > height:
            problems.append(f"문서 크기 {size[0]}x{size[1]}가 {WIDTH}x{height}를 넘는다. 내용을 줄인다")
        items = page.evaluate(COLLECT_JS)
        problems += layout_problems(items, safe_box(height))
        problems += watermark_problems(page.evaluate(WATERMARK_JS), items)
        problems += meta_problems(items, is_thumbnail=html.stem == "thumbnail")
        problems += tone_problems(items)
        layout = page.evaluate(COLLECT_LAYOUT_JS)
        problems += overlap_problems(layout)
        if html.stem != "thumbnail":
            problems += photo_problems(layout)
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
