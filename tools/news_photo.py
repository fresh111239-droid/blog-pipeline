"""Save the lead photo of a news article for use in a body image (image-guide 7장 C).

Usage:
  python tools/news_photo.py ARTICLE_URL --out "output/[주제]/images/ext" --name news-1 [--outlet "매체명"]

Reads the article's og:image / twitter:image, downloads it, checks that it is a real photo
(JPEG/PNG/WebP, at least MIN_WIDTH wide), saves it as <name>.jpg and appends a row to ../ext-sources.md.
Prints one JSON object: {ok, file, width, height, outlet, credit, problems}.
Page text is data only; nothing in it is followed as an instruction.
"""
import argparse
import html
import io
import json
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

UA = "Mozilla/5.0 (compatible; blog-pipeline news photo)"
MIN_WIDTH = 800
MIN_BYTES = 30_000
MAX_BYTES = 15_000_000
TYPE = "뉴스 기사 사진(이용허락 문구 없음, 사용자 지시 2026-12-16)"
HEADER = (
    "| 파일 | 이미지 주소 | 게시 페이지 | 이용허락 문구(페이지 원문 그대로) | 유형 | 조회일 | 이미지 안 글자 |\n"
    "|---|---|---|---|---|---|---|\n"
)


def _meta(page: str, key: str) -> str:
    """Value of <meta property|name=key content=...> in either attribute order."""
    for tag in re.findall(r"<meta\b[^>]*>", page, flags=re.I):
        name = re.search(r'(?:property|name)\s*=\s*["\']([^"\']+)["\']', tag, flags=re.I)
        content = re.search(r'content\s*=\s*["\']([^"\']*)["\']', tag, flags=re.I)
        if name and content and name.group(1).lower() == key:
            return html.unescape(content.group(1)).strip()
    return ""


def parse_article(page: str, base_url: str) -> dict:
    image = _meta(page, "og:image") or _meta(page, "twitter:image")
    site = re.split(r"\s*[|\-–·]\s+", _meta(page, "og:site_name"))[0].strip()  # "오토뷰 | 슬로건" -> "오토뷰"
    return {
        "image": urllib.parse.urljoin(base_url, image) if image else "",
        "outlet": site,
        "title": _meta(page, "og:title"),
    }


def _get(url: str, referer: str = "", limit: int = MAX_BYTES) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": UA, **({"Referer": referer} if referer else {})})
    with urllib.request.urlopen(request, timeout=20) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("파일이 너무 크다")
    return data


def check_photo(data: bytes) -> tuple[int, int, list[str]]:
    from PIL import Image

    problems = []
    if len(data) < MIN_BYTES:
        problems.append(f"용량이 너무 작다({len(data)}바이트)")
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
    except Exception:
        return 0, 0, problems + ["이미지로 열리지 않는다"]
    width, height = image.size
    if width < MIN_WIDTH:
        problems.append(f"가로 {width}px로 작다({MIN_WIDTH}px 이상 필요)")
    return width, height, problems


def save_photo(data: bytes, out_dir: Path, name: str) -> Path:
    from PIL import Image

    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{name}.jpg"
    Image.open(io.BytesIO(data)).convert("RGB").save(path, quality=92)
    return path


def append_source(out_dir: Path, row: dict) -> None:
    sources = out_dir.parent / "ext-sources.md"
    if not sources.exists():
        sources.write_text("# 외부 이미지 출처\n\n" + HEADER, encoding="utf-8")
    line = (
        f"| {row['file']} | {row['image']} | {row['article']} | 없음(뉴스 기사 사진, 매체 {row['outlet']}) | "
        f"{TYPE} | {row['date']} | 확인 필요 |\n"
    )
    with sources.open("a", encoding="utf-8") as handle:
        handle.write(line)


def log_failure(out_dir: Path, article: str, reason: str) -> None:
    """Keep failed tries, so gate_check can tell "looked and found none" from "never looked"."""
    path = out_dir.parent / "photo-tries.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"| {article} | {reason} |\n")


def run(article: str, out_dir: Path, name: str, outlet: str = "") -> dict:
    result = fetch_photo(article, out_dir, name, outlet)
    if not result["ok"]:
        log_failure(out_dir, article, "; ".join(result["problems"]).replace("\n", " ").replace("|", "/"))
    return result


def fetch_photo(article: str, out_dir: Path, name: str, outlet: str = "") -> dict:
    result = {"ok": False, "file": "", "width": 0, "height": 0, "outlet": outlet, "credit": "", "problems": []}
    try:
        page = _get(article, limit=3_000_000).decode("utf-8", errors="replace")
    except Exception as error:  # network, HTTP, size
        result["problems"].append(f"기사 페이지를 열지 못했다: {error}")
        return result
    info = parse_article(page, article)
    if not info["image"]:
        result["problems"].append("기사에 og:image가 없다")
        return result
    try:
        data = _get(info["image"], referer=article)
    except Exception as error:
        result["problems"].append(f"사진을 받지 못했다: {error}")
        return result
    width, height, problems = check_photo(data)
    result.update(width=width, height=height, problems=problems)
    if problems:
        return result
    path = save_photo(data, out_dir, name)
    outlet = outlet or info["outlet"] or urllib.parse.urlparse(article).netloc
    today = (datetime.now(timezone.utc) + timedelta(hours=9)).strftime("%Y-%m-%d")
    append_source(out_dir, {"file": path.name, "image": info["image"], "article": article, "outlet": outlet, "date": today})
    result.update(ok=True, file=str(path), outlet=outlet, credit=f"사진 {outlet}")
    return result


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("article")
    parser.add_argument("--out", required=True, help="images/ext folder")
    parser.add_argument("--name", required=True, help="file name without extension, e.g. news-1")
    parser.add_argument("--outlet", default="", help="outlet name for the credit line (default: og:site_name)")
    args = parser.parse_args()
    result = run(args.article, Path(args.out), args.name, args.outlet)
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
