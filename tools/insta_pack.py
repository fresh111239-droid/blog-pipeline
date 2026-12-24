"""Build the day's Instagram set (4:5 JPEG slides + caption per post) and push it to its own branch.

The daily routine runs this after the blog posts are finished:

    python tools/insta_pack.py "output/2026-12-24" --push

For every post folder under `최우선 글감/` it writes, under --out (default `output/[date]/insta`):
    [date]/01/01.jpg … 10.jpg   thumbnail first (padded to 4:5), then body images in post order
    [date]/manifest.json        title, category, blog, caption and slide list per post

Body images built from a news photo (`images/src/body-N.html` that uses `ext/news-`) are left out:
Instagram takes copyright reports harder than the blog does (2026-12-23 decision).
With --push the set is committed on an orphan branch `claude/insta-[date]` without touching the
working tree; `.github/workflows/instagram-publish.yml` posts from that branch.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageEnhance, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blog_index import blog_for  # noqa: E402
from build_upload import AI_NOTICE_HEAD, SUMMARY_MARKS, canonical_category  # noqa: E402
from yo_style import polite

SLIDE_W, SLIDE_H = 1080, 1350  # 4:5. The first slide sets the carousel ratio for every slide.
MAX_SLIDES = 10
JPEG_QUALITY = 90
CAPTION_MAX = 2200
HASHTAGS_MAX = 30
POSTS_DIR = "최우선 글감"
BRANCH_PREFIX = "claude/insta-"
IMAGE_LINE_RE = re.compile(r"^!\[(?P<alt>[^\]]*)\]\((?P<src>[^)]+)\)\s*$")
FOLDER_RE = re.compile(r"^\[(?P<cat>[^\]]+)\]\s*(?P<name>.+)$")
LINK_RE = re.compile(r"\[([^\]]+)\]\((?:https?://)[^)]+\)")
HASHTAG_LINE_RE = re.compile(r"^#[^\s#]+(?:\s+#[^\s#]+)*\s*$")
NEWS_PHOTO_MARK = "ext/news-"
MORE_LINE = "자세한 내용은 프로필 링크의 블로그 글에 정리했어요."


def plain(text: str) -> str:
    """Markdown emphasis and links -> plain text for the caption."""
    text = LINK_RE.sub(r"\1", text)
    return re.sub(r"\*\*|==", "", text).strip()


def post_category(folder: Path) -> str:
    """'[대출·정책] 청년 버팀목' -> '대출 / 정책' (folder names write the slash as a middle dot)."""
    m = FOLDER_RE.match(folder.name)
    if not m:
        return ""
    cat = m.group("cat")
    return canonical_category("대출 / 정책" if cat == "대출·정책" else cat)


def parse_final(md: str) -> dict:
    """Title, summary lines, first paragraph, body images (alt, src), hashtags, AI notice."""
    lines = [line.rstrip() for line in md.splitlines()]
    title = next((line[2:].strip() for line in lines if line.startswith("# ")), "")
    summary = [plain(line) for line in lines if line and line[0] in SUMMARY_MARKS]
    images = [(m.group("alt"), m.group("src")) for line in lines if (m := IMAGE_LINE_RE.match(line))]
    tags = next((line.split() for line in lines if HASHTAG_LINE_RE.match(line)), [])
    notice = next((line.strip() for line in lines if line.startswith(AI_NOTICE_HEAD)), "")
    first_para = ""
    for line in lines:
        s = line.strip()
        if s and not s.startswith(("#", "!", "|", "-", "▍", "※", "[")) and s[:1] not in SUMMARY_MARKS:
            first_para = plain(s)
            break
    return {"title": title, "summary": summary, "images": images, "tags": tags,
            "notice": notice, "first_para": first_para}


def build_caption(info: dict) -> str:
    parts = [info["title"], ""]
    lead = info["summary"] if info["summary"] else [info["first_para"]]
    parts += [line for line in (polite(text) for text in lead) if line]  # captions speak in ~요
    parts += ["", MORE_LINE]
    if info["notice"]:
        parts += ["", info["notice"]]
    tags = list(dict.fromkeys(info["tags"]))[:HASHTAGS_MAX]
    if tags:
        parts += ["", " ".join(tags)]
    caption = "\n".join(parts).strip()
    if len(caption) > CAPTION_MAX:  # cut the summary, never the hashtags
        tail = "\n\n" + " ".join(tags) if tags else ""
        caption = caption[: CAPTION_MAX - len(tail) - 1].rstrip() + "…" + tail
    return caption


PHOTO_COLORS = 4000  # flat cards measure 2.4-3.4k colours at 270x338; a card with a photo band 4.8k+, photos 13k+


def looks_like_photo(path: Path) -> bool:
    with Image.open(path) as img:
        small = img.convert("RGB").resize((270, 338))
    return len(small.getcolors(maxcolors=270 * 338) or ()) > PHOTO_COLORS


def uses_news_photo(images_dir: Path, src: str) -> bool:
    """True if the body image was built from an outside photo. Uses images/src/*.html when present;
    folders copied from Drive have no src/, so then any photo-like slide in a post that has
    images/ext/ is treated as one (the cautious side)."""
    html = images_dir / "src" / (Path(src).stem + ".html")
    try:
        return NEWS_PHOTO_MARK in html.read_text(encoding="utf-8")
    except OSError:
        pass
    ext = images_dir / "ext"
    if not ext.is_dir() or not any(ext.iterdir()):
        return False
    return looks_like_photo(images_dir / Path(src).name)


def pad_to_slide(img: Image.Image) -> Image.Image:
    """Square thumbnail -> 1080x1350: the picture in the middle, a blurred darker copy above and below."""
    img = img.convert("RGB")
    scale = max(SLIDE_W / img.width, SLIDE_H / img.height)
    cover = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
    left, top = (cover.width - SLIDE_W) // 2, (cover.height - SLIDE_H) // 2
    bg = cover.crop((left, top, left + SLIDE_W, top + SLIDE_H)).filter(ImageFilter.GaussianBlur(40))
    bg = ImageEnhance.Brightness(bg).enhance(0.55)
    fit = min(SLIDE_W / img.width, SLIDE_H / img.height)
    front = img.resize((round(img.width * fit), round(img.height * fit)), Image.LANCZOS)
    bg.paste(front, ((SLIDE_W - front.width) // 2, (SLIDE_H - front.height) // 2))
    return bg


def to_slide(path: Path) -> Image.Image:
    img = Image.open(path)
    if img.size == (SLIDE_W, SLIDE_H):
        return img.convert("RGB")
    return pad_to_slide(img)


def pack_post(folder: Path, out_dir: Path, rel: str) -> dict | None:
    final = folder / "final.md"
    if not final.exists():
        return None
    info = parse_final(final.read_text(encoding="utf-8"))
    images_dir = folder / "images"
    sources: list[tuple[Path, str]] = []
    thumb = images_dir / "thumbnail.png"
    if thumb.exists():
        sources.append((thumb, info["title"]))
    for alt, src in info["images"]:
        path = folder / src
        if path.exists() and not uses_news_photo(images_dir, src):
            sources.append((path, alt))
    sources = sources[:MAX_SLIDES]
    if not sources:
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    slides = []
    for n, (path, alt) in enumerate(sources, 1):
        name = f"{n:02d}.jpg"
        to_slide(path).save(out_dir / name, "JPEG", quality=JPEG_QUALITY, optimize=True)
        slides.append({"file": f"{rel}/{name}", "alt": plain(alt)[:300]})
    category = post_category(folder)
    return {"id": rel, "folder": folder.name, "title": info["title"], "category": category,
            "blog": blog_for(category) if category else "", "caption": build_caption(info), "images": slides}


def pack_day(day: Path, out_root: Path) -> dict:
    date = day.name
    folders = sorted(p for p in (day / POSTS_DIR).glob("*") if p.is_dir())
    posts = []
    for folder in folders:
        rel = f"{len(posts) + 1:02d}"
        post = pack_post(folder, out_root / date / rel, rel)
        if post:
            posts.append(post)
    manifest = {"date": date, "posts": posts}
    (out_root / date).mkdir(parents=True, exist_ok=True)
    (out_root / date / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    return manifest


def git(*args: str, env: dict | None = None, repo: Path) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True,
                          env=env).stdout.strip()


def push_set(out_root: Path, date: str, repo: Path) -> str:
    """Commit out_root as the only content of orphan branch claude/insta-[date] and push it (forced,
    so a rerun on the same day replaces the set). The working tree and current branch are untouched."""
    branch = BRANCH_PREFIX + date
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(tmp) / "index")}
        env.setdefault("GIT_AUTHOR_NAME", "blog-pipeline")
        env.setdefault("GIT_AUTHOR_EMAIL", "blog-pipeline@users.noreply.github.com")
        env.setdefault("GIT_COMMITTER_NAME", env["GIT_AUTHOR_NAME"])
        env.setdefault("GIT_COMMITTER_EMAIL", env["GIT_AUTHOR_EMAIL"])
        git("--work-tree", str(out_root), "add", "-A", "--", date, env=env, repo=repo)
        tree = git("write-tree", env=env, repo=repo)
        commit = git("commit-tree", tree, "-m", f"Instagram set for {date}", env=env, repo=repo)
    git("push", "--force", "origin", f"{commit}:refs/heads/{branch}", repo=repo)
    return branch


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("day", help="output/[YYYY-MM-DD] folder")
    parser.add_argument("--out", help="where to write the set (default: [day]/insta)")
    parser.add_argument("--push", action="store_true", help="push the set to claude/insta-[date]")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    day = Path(args.day)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day.name) or not day.is_dir():
        print(json.dumps({"ok": False, "problems": [f"날짜 폴더가 아니다: {day}"]}, ensure_ascii=False))
        return 2
    out_root = Path(args.out) if args.out else day / "insta"
    manifest = pack_day(day, out_root)
    report = {"ok": bool(manifest["posts"]), "date": manifest["date"],
              "posts": [{"id": p["id"], "title": p["title"], "slides": len(p["images"])} for p in manifest["posts"]],
              "problems": [] if manifest["posts"] else ["인스타 묶음에 넣을 글이 없다"]}
    if args.push and manifest["posts"]:
        try:
            report["branch"] = push_set(out_root, manifest["date"], Path(__file__).resolve().parents[1])
        except subprocess.CalledProcessError as exc:
            report["ok"] = False
            report["problems"].append(f"push 실패: {(exc.stderr or '').strip()[:300]}")
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
