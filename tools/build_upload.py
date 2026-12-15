"""Build the Naver and Tistory upload files from a post's final.md.

Usage: python tools/build_upload.py output/[주제] --category 부동산
Writes two files into the post folder:
  네이버 전용 업로드 파일.html, 티스토리 전용 업로드 파일.html
Each has an info box (title, category, tags; not copied) and the body.
Images are embedded as base64 so one copy carries text and images
together. A "본문 복사" button copies the rendered body; the Tistory file
also has "HTML 복사" for the editor's HTML mode. Prints a JSON report and
exits 1 when an image is missing or a marker is left.
"""
import argparse
import base64
import functools
import html
import io
import json
import re
import sys
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlparse

NAVER_FILE = "네이버 전용 업로드 파일.html"
TISTORY_FILE = "티스토리 전용 업로드 파일.html"
NAVER_BODY_LIMIT = 4_800_000  # 네이버 에디터 본문 입력 5MB 제한에 여유를 둔 값(바이트)
CATEGORIES = (
    "국내경제", "해외경제", "암호화폐", "부동산", "대출 / 정책",
    "자동차", "게임", "AI", "애니", "방송", "스포츠", "만화", "건강", "연예",
)
# 2026-12-12 이름 변경 전 글(폴더 `[해외주식] ...`, 이미지 태그 "해외주식 · ...")과 옛 입력 md를 읽을 때만 쓴다.
LEGACY_CATEGORIES = {"국내주식": "국내경제", "해외주식": "해외경제"}


def canonical_category(name: str) -> str:
    """Current name for a category (old stock names map to the economy names)."""
    return LEGACY_CATEGORIES.get(name, name)

# 2026-12-13 사용자 결정: 네이버 본문 글꼴은 마루부리. 에디터가 알아보는 이름이 여러 가지라 이름을 나열한다.
FONT = "'마루부리','MaruBuri','마루 부리','나눔마루부리','NanumMaruBuri','Batang',serif"
# 티스토리는 이번 변경에서 빠졌다(사용자: 네이버 본문만). 표 칸의 기존 글꼴을 그대로 둔다.
TISTORY_TABLE_FONT = "'나눔고딕','NanumGothic','Nanum Gothic','Malgun Gothic',sans-serif"
TEXT = "#333333"
GRAY = "#888888"


class Block(NamedTuple):
    kind: str          # title h2 h3 p summary warn note notice related table list image hashtags sources
    text: str = ""
    rows: tuple = ()   # table rows or list items
    src: str = ""      # image path
    caption: str = ""


IMAGE_RE = re.compile(r"^!\[(?P<alt>[^\]]*)\]\((?P<src>[^)]+)\)\s*$")
CAPTION_RE = re.compile(r"^\*(?!\*)(?P<cap>.+?)\*\s*$")
SECTION_RE = re.compile(r"^(?:#{2,3}\s*)?▍\s*(?P<t>.+)$")
H3_RE = re.compile(r"^(?:###\s+(?P<a>.+)|\*\*(?P<b>[^*]+)\*\*)\s*$")
HASHTAG_RE = re.compile(r"^#\S+(?:\s+#\S+)*\s*$")
SUMMARY_MARKS = "①②③④⑤⑥⑦⑧⑨"
RELATED_HEAD = "이전 글도 보고 가세요"
LINK_RE = re.compile(r"\[(?P<t>[^\]]+)\]\((?P<u>https?://[^)\s]+)\)")
AI_NOTICE_HEAD = "※ 일부 이미지는 AI"
CARDS_FILE = "link_cards.json"


def parse(md: str) -> list[Block]:
    """Turn final.md into blocks. Paragraphs are separated by blank lines."""
    lines = md.splitlines()
    blocks: list[Block] = []
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        if not line.strip() or line.strip() == "---":
            i += 1
            continue
        if line.startswith("# "):
            blocks.append(Block("title", line[2:].strip()))
        elif m := IMAGE_RE.match(line):
            cap = ""
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            if j < len(lines) and (c := CAPTION_RE.match(lines[j].strip())):
                cap, i = c.group("cap"), j
            blocks.append(Block("image", m.group("alt"), src=m.group("src"), caption=cap))
        elif m := SECTION_RE.match(line):
            blocks.append(Block("h2", "▍" + m.group("t").strip()))
        elif m := H3_RE.match(line):
            blocks.append(Block("h3", (m.group("a") or m.group("b")).strip()))
        elif line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                cells = tuple(c.strip() for c in lines[i].strip().strip("|").split("|"))
                if not all(re.fullmatch(r":?-{3,}:?", c) for c in cells):
                    rows.append(cells)
                i += 1
            blocks.append(Block("table", rows=tuple(rows)))
            continue
        elif line.lstrip().startswith(("- ", "* ")):
            items = []
            while i < len(lines) and lines[i].lstrip().startswith(("- ", "* ")):
                items.append(lines[i].lstrip()[2:].strip())
                i += 1
            kind = "sources" if blocks and blocks[-1].kind == "p" and blocks[-1].text == "참고 출처" else "list"
            if kind == "sources":
                blocks[-1] = Block("sources_head", "참고 출처")
            blocks.append(Block(kind, rows=tuple(items)))
            continue
        elif OLIST_RE.match(line):
            items = []
            while i < len(lines) and OLIST_RE.match(lines[i].rstrip()):
                items.append(re.sub(r"^\d{1,2}\.\s+", "", lines[i].strip()))
                i += 1
            blocks.append(Block("olist", rows=tuple(items)))
            continue
        elif HASHTAG_RE.match(line):
            blocks.append(Block("hashtags", line.strip()))
        elif line[0] in SUMMARY_MARKS:
            blocks.append(Block("summary", line.strip()))
        elif line.startswith("⚠️"):
            blocks.append(Block("warn", line.strip()))
        elif line.startswith(AI_NOTICE_HEAD):
            text = line.strip()
            if i + 1 < len(lines) and lines[i + 1].strip().startswith("문제 소지가"):
                i += 1
                text += "\n" + lines[i].strip()
            blocks.append(Block("notice", text))
        elif line.startswith("※"):
            blocks.append(Block("note", line.strip()))
        else:
            para = [line.strip()]
            while i + 1 < len(lines) and lines[i + 1].strip() and not _starts_block(lines[i + 1]):
                i += 1
                para.append(lines[i].strip())
            text = " ".join(para)
            blocks.append(Block("hl" if HL_RE.match(text) else "p", text))
        i += 1
    return _related_blocks(blocks)


def _related_blocks(blocks: list[Block]) -> list[Block]:
    """'이전 글도 보고 가세요: [제목](주소)' 줄과 목록 형태를 related 블록(제목·주소 쌍)으로 바꾼다."""
    out: list[Block] = []
    skip = False
    for n, b in enumerate(blocks):
        if skip:
            skip = False
            continue
        if b.kind == "p" and b.text.startswith(RELATED_HEAD):
            links = tuple((m.group("t"), m.group("u")) for m in LINK_RE.finditer(b.text))
            nxt = blocks[n + 1] if n + 1 < len(blocks) else None
            if not links and nxt is not None and nxt.kind == "list":
                links = tuple((m.group("t"), m.group("u")) for r in nxt.rows if (m := LINK_RE.search(r)))
                skip = bool(links)
            if links:
                out.append(Block("related", RELATED_HEAD, rows=links))
                continue
        out.append(b)
    return out


def _starts_block(line: str) -> bool:
    s = line.strip()
    return bool(s.startswith(("#", "|", "- ", "* ", "!", "▍", "⚠️", "※")) or s[:1] in SUMMARY_MARKS
                or OLIST_RE.match(s)
                or SECTION_RE.match(s) or H3_RE.match(s))


HIGHLIGHT = "#E4F7BE"  # 연두 형광펜. `==문장==`으로 표시한 핵심 문장에 배경색으로 입힌다.
HL_RE = re.compile(r"^==(.+)==$")
OLIST_RE = re.compile(r"^\d{1,2}\.\s+\S")
CIRCLED = "①②③④⑤⑥⑦⑧⑨"


def _highlight(bold_tag: str, inner: str) -> str:
    """Naver's editor keeps a span background; Tistory gets <mark>."""
    if bold_tag == "b":
        return f'<span style="background-color:{HIGHLIGHT}">{inner}</span>'
    return f'<mark style="background-color:{HIGHLIGHT};color:inherit">{inner}</mark>'


def inline(text: str, bold_tag: str) -> str:
    out = html.escape(text, quote=False)
    out = re.sub(r"\*\*(.+?)\*\*", rf"<{bold_tag}>\1</{bold_tag}>", out)
    out = re.sub(r"==(.+?)==", lambda m: _highlight(bold_tag, m.group(1)), out)
    return re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', out)


LARGE_IMAGE_BYTES = 1_000_000  # 이보다 큰 PNG(사진이 들어간 대표 이미지 등)는 JPEG로 넣는다
JPEG_QUALITY = 88


def jpeg_bytes(path: Path) -> bytes | None:
    """Re-encode a large PNG as JPEG on a white background. None if Pillow is missing."""
    try:
        from PIL import Image
    except ImportError:
        return None
    with Image.open(path) as img:
        rgba = img.convert("RGBA")
        flat = Image.new("RGB", rgba.size, (255, 255, 255))
        flat.paste(rgba, mask=rgba.getchannel("A"))
    out = io.BytesIO()
    flat.save(out, "JPEG", quality=JPEG_QUALITY, optimize=True)
    return out.getvalue()


def _encoded(path: Path) -> tuple[str, bytes]:
    """(mime, bytes) to embed. Cached per file version so both pages share one conversion."""
    stat = path.stat()
    return _encode_cached(path, stat.st_mtime_ns, stat.st_size)


@functools.lru_cache(maxsize=None)
def _encode_cached(path: Path, _mtime_ns: int, _size: int) -> tuple[str, bytes]:
    raw = path.read_bytes()
    if len(raw) > LARGE_IMAGE_BYTES:
        jpg = jpeg_bytes(path)
        if jpg is not None and len(jpg) < len(raw):
            return "image/jpeg", jpg
    return "image/png", raw


def data_uri(folder: Path, src: str) -> str:
    mime, data = _encoded((folder / src).resolve())
    return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")


# ---------- self-check of the written pages (gate A) ----------

DATA_URI_RE = re.compile(r"data:image/[a-z]+;base64,[A-Za-z0-9+/=*]*")
TAG_RE = re.compile(r"<[^>]+>")
TAG_LINE_RE = re.compile(r"#[^\s#<]+(?:\s+#[^\s#<]+)+")
LEFTOVERS = ("**", "==", "[IMAGE :")


def _body(page: str) -> str:
    return page.split('<div id="body">', 1)[1].split("</div></div>", 1)[0]


def verify_pages(naver: str, tistory: str, body_images: int, has_thumb: bool,
                 title: str, card_images: int = 0) -> tuple[list[str], dict]:
    """Check the written pages the way gate A does, so one command answers it."""
    problems: list[str] = []
    nb, tb = _body(naver), _body(tistory)
    n_imgs, t_imgs = nb.count("<img"), tb.count("<img")
    want_n = body_images + card_images  # 관련 글 카드의 대표 이미지도 <img>다
    want_t = want_n + (1 if has_thumb else 0)
    if n_imgs != want_n:
        problems.append(f"네이버 <img {n_imgs}개 (기준 본문 이미지 {body_images}개 + 카드 {card_images}개, 대표 제외)")
    if t_imgs != want_t:
        problems.append(f"티스토리 <img {t_imgs}개 (기준 {want_t}개, 대표 포함)")
    for name, body in (("네이버", nb), ("티스토리", tb)):
        srcs = re.findall(r'<img src="([^"]{0,40})', body)
        if any(not re.match(r"data:image/(png|jpeg);base64,", s) for s in srcs):
            problems.append(f"{name} 이미지가 base64로 들어 있지 않다")
    leftovers = sorted({m for body in (nb, tb) for m in LEFTOVERS if m in DATA_URI_RE.sub("", body)})
    problems += [f"변환되지 않은 표시 '{m}'가 남았다" for m in leftovers]
    if "class=" in nb:
        problems.append("네이버 본문에 class=가 있다(인라인 서식만 쓴다)")
    if re.search(r"<h[1-6]", nb):
        problems.append("네이버 본문에 <h1>~<h6>가 있다")
    if "<h1" in tb:
        problems.append("티스토리 본문에 <h1>이 있다")
    if TAG_LINE_RE.search(TAG_RE.sub(" ", DATA_URI_RE.sub("", tb))):
        problems.append("티스토리 본문에 해시태그 줄이 있다(태그 칸에 넣는다)")
    for name, body in (("네이버", nb), ("티스토리", tb)):
        if title and TAG_RE.sub("", body).strip().startswith(title):
            problems.append(f"{name} 본문 첫머리에 글 제목이 있다")
    return problems, {"naver_imgs": n_imgs, "tistory_imgs": t_imgs, "leftovers": leftovers}


# ---------- Naver: inline styles only, editor-friendly ----------

def _np(content: str, size: int = 16, bold: bool = False, color: str = TEXT, align: str = "left") -> str:
    weight = "font-weight:bold;" if bold else ""
    return (f'<p style="margin:0;font-family:{FONT};font-size:{size}px;line-height:1.8;'
            f'color:{color};text-align:{align};{weight}">{content}</p>')


BLANK = '<p style="margin:0"><br></p>'
CARD_DESC_MAX = 62
CARD_GREEN = "#03c75a"


def load_cards(folder: Path) -> dict:
    path = folder / CARDS_FILE
    if not path.is_file():
        return {}
    try:
        return {c["url"]: c for c in json.loads(path.read_text(encoding="utf-8"))}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def _link_card(title: str, url: str, card: dict, folder: Path, font: str) -> str:
    """네이버 링크 미리보기 카드처럼 보이는 표(위 이미지, 아래 제목·설명·도메인). 카드 전체가 링크다."""
    shown_title = html.escape(card.get("title") or title)
    desc = card.get("description") or ""
    desc = html.escape(desc if len(desc) <= CARD_DESC_MAX else desc[:CARD_DESC_MAX].rstrip() + "…")
    domain = html.escape(card.get("domain") or urlparse(url).netloc.removeprefix("m."))
    href = html.escape(url, quote=True)
    img = ""
    if card.get("image") and (folder / card["image"]).is_file():
        img = (f'<tr><td style="padding:0;line-height:0"><a href="{href}"><img src="{data_uri(folder, card["image"])}" '
               f'alt="{shown_title}" style="width:100%;display:block;border:0"></a></td></tr>')
    text_td = ("padding:14px 18px 16px;border-top:1px solid #e5e5e5;" if img else "padding:16px 18px;")
    body = (f'<a href="{href}" style="text-decoration:none"><span style="display:block;font-family:{font};font-size:15px;'
            f'line-height:1.5;color:#222222;font-weight:normal">{shown_title}</span>')
    if desc:
        body += (f'<span style="display:block;margin-top:6px;font-family:{font};font-size:13px;line-height:1.5;'
                 f'color:#9a9a9a">{desc}</span>')
    body += (f'<span style="display:block;margin-top:8px;font-family:{font};font-size:13px;line-height:1.4;'
             f'color:{CARD_GREEN}">{domain}</span></a>')
    return (f'<table style="border-collapse:collapse;width:450px;max-width:100%;border:1px solid #dddddd">{img}'
            f'<tr><td style="{text_td}background-color:#ffffff">{body}</td></tr></table>')


def related_cards(b: Block, folder: Path, font: str, head_html: str) -> list[str]:
    cards = load_cards(folder)
    out = [head_html, BLANK]
    for title, url in b.rows:
        out += [_link_card(title, url, cards.get(url, {}), folder, font), BLANK]
    return out


def _box(content: str, bg: str, bar: str) -> str:
    return (f'<table style="border-collapse:collapse;width:100%"><tr><td style="background-color:{bg};'
            f'border-left:4px solid {bar};padding:14px 18px">{content}</td></tr></table>')


def _table(rows: tuple, bold_tag: str, font: str = FONT) -> str:
    cell = f"border:1px solid #cccccc;padding:8px 10px;font-family:{font};font-size:15px;line-height:1.6;color:{TEXT}"
    out = ['<table style="border-collapse:collapse;width:100%">']
    for n, row in enumerate(rows):
        tag, extra = ("th", "background-color:#f2f2f2;font-weight:bold;") if n == 0 else ("td", "")
        out.append("<tr>" + "".join(f'<{tag} style="{cell};{extra}">{inline(c, bold_tag)}</{tag}>' for c in row) + "</tr>")
    out.append("</table>")
    return "".join(out)


def naver_body(blocks: list[Block], folder: Path) -> str:
    """Naver body. The representative image is NOT embedded: the editor caps the body
    at about 5MB and the thumbnail alone can exceed it, so the user inserts it by hand."""
    out: list[str] = []
    summary_run: list[str] = []

    def flush_summary():
        if summary_run:
            out.extend([_box("".join(_np(inline(s, "b")) for s in summary_run), "#f7f7f7", "#bbbbbb"), BLANK])
            summary_run.clear()

    for b in blocks:
        if b.kind != "summary":
            flush_summary()
        if b.kind == "title":
            continue
        if b.kind == "summary":
            summary_run.append(b.text)
        elif b.kind == "h2":
            out += [BLANK, BLANK, _np(inline(b.text, "b"), 24, True), BLANK]
        elif b.kind == "h3":
            out += [_np(inline(b.text, "b"), 19, True), BLANK]
        elif b.kind in ("p", "list"):
            texts = [b.text] if b.kind == "p" else [f"· {t}" for t in b.rows]
            out += [_np(inline(t, "b")) for t in texts] + [BLANK]
        elif b.kind == "hl":
            out += [BLANK, _np(inline(b.text, "b"), 17, align="center"), BLANK]
        elif b.kind == "olist":
            out += [_np(inline(f"{CIRCLED[n] if n < len(CIRCLED) else str(n + 1) + '.'} {t}", "b"))
                    for n, t in enumerate(b.rows)] + [BLANK]
        elif b.kind == "table":
            out += [_table(b.rows, "b"), BLANK]
        elif b.kind == "image":
            out += [BLANK, f'<p style="margin:0;text-align:center"><img src="{data_uri(folder, b.src)}" alt="{html.escape(b.text)}" style="max-width:100%"></p>']
            if b.caption:
                out.append(_np(inline(b.caption, "b"), 13, color=GRAY, align="center"))
            out.append(BLANK)
        elif b.kind == "warn":
            out += [_box(_np(inline(b.text, "b"), 15), "#fff8e1", "#f0b400"), BLANK]
        elif b.kind == "note":
            out += [_np(inline(b.text, "b"), 13, color=GRAY), BLANK]
        elif b.kind == "notice":
            out += [BLANK, _np("<br>".join(html.escape(t) for t in b.text.split("\n")), 13, color=GRAY), BLANK]
        elif b.kind == "related":
            out += related_cards(b, folder, FONT, _np(html.escape(b.text), 15, True))
        elif b.kind == "sources_head":
            out.append(_np("참고 출처", 15, True))
        elif b.kind == "sources":
            out += [_np(inline(f"· {t}", "b"), 13, color=GRAY) for t in b.rows] + [BLANK]
        elif b.kind == "hashtags":
            out += [_np(html.escape(b.text), 16, color="#2e6fd8"), BLANK]
    flush_summary()
    return "".join(out)


# ---------- Tistory: semantic HTML, the skin decides fonts ----------

def tistory_body(blocks: list[Block], folder: Path, thumb: str | None, title: str) -> str:
    out: list[str] = []
    if thumb:
        out.append(f'<figure><img src="{data_uri(folder, thumb)}" alt="{html.escape(title)}"></figure>')
    summary_run: list[str] = []

    def flush_summary():
        if summary_run:
            out.append("<blockquote>" + "".join(f"<p>{inline(s, 'strong')}</p>" for s in summary_run) + "</blockquote>")
            summary_run.clear()

    for b in blocks:
        if b.kind != "summary":
            flush_summary()
        if b.kind in ("title", "hashtags"):
            continue
        if b.kind == "summary":
            summary_run.append(b.text)
        elif b.kind == "h2":
            out.append(f"<h2>{inline(b.text.lstrip('▍').strip(), 'strong')}</h2>")
        elif b.kind == "h3":
            out.append(f"<h3>{inline(b.text, 'strong')}</h3>")
        elif b.kind == "p":
            out.append(f"<p>{inline(b.text, 'strong')}</p>")
        elif b.kind == "hl":
            out.append(f'<p style="text-align:center">{inline(b.text, "strong")}</p>')
        elif b.kind == "list":
            out.append("<ul>" + "".join(f"<li>{inline(t, 'strong')}</li>" for t in b.rows) + "</ul>")
        elif b.kind == "olist":
            out.append("<ol>" + "".join(f"<li>{inline(t, 'strong')}</li>" for t in b.rows) + "</ol>")
        elif b.kind == "table":
            out.append(_table(b.rows, "strong", TISTORY_TABLE_FONT))
        elif b.kind == "image":
            cap = f"<figcaption>{inline(b.caption, 'strong')}</figcaption>" if b.caption else ""
            out.append(f'<figure><img src="{data_uri(folder, b.src)}" alt="{html.escape(b.text)}">{cap}</figure>')
        elif b.kind == "warn":
            out.append(f"<blockquote><p>{inline(b.text, 'strong')}</p></blockquote>")
        elif b.kind == "note":
            out.append(f"<p><small>{inline(b.text, 'strong')}</small></p>")
        elif b.kind == "notice":
            out.append("<p><small>" + "<br>".join(html.escape(t) for t in b.text.split("\n")) + "</small></p>")
        elif b.kind == "related":
            out += related_cards(b, folder, TISTORY_TABLE_FONT, f"<p><strong>{html.escape(b.text)}</strong></p>")
        elif b.kind == "sources_head":
            out.append("<h3>참고 출처</h3>")
        elif b.kind == "sources":
            out.append("<ul>" + "".join(f"<li>{inline(t, 'strong')}</li>" for t in b.rows) + "</ul>")
    flush_summary()
    return "\n".join(out)


# ---------- page shell ----------

PAGE = """<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{page_title}</title>
<style>
body{{margin:0;background:#eef0f4;font-family:'Malgun Gothic',sans-serif}}
.info{{max-width:760px;margin:24px auto 0;background:#fff;border:1px solid #d9dce5;border-radius:10px;padding:18px 22px;font-size:14px;color:#333}}
.info h1{{font-size:17px;margin:0 0 10px}} .info dt{{font-weight:bold;margin-top:8px}} .info dd{{margin:2px 0 0}}
.info button{{font-size:15px;padding:9px 16px;margin:12px 8px 0 0;border:1px solid #888;border-radius:6px;background:#fff;cursor:pointer}}
.info .done{{color:#1f7a3d;margin-left:4px}}
.paper{{max-width:760px;margin:16px auto 40px;background:#fff;border:1px solid #d9dce5;padding:32px 40px}}
{extra_css}
</style></head><body>
<div class="info">
<h1>{platform} 업로드 정보 (이 상자는 복사되지 않습니다)</h1>
<dl>
<dt>제목 (제목 칸에 입력)</dt><dd>{title}</dd>
<dt>카테고리</dt><dd>{category}</dd>
<dt>태그</dt><dd>{tags}</dd>
{notes}
</dl>
{buttons}<span class="done" id="done"></span>
</div>
<div class="paper"><div id="body">{body}</div></div>
<script>
function selectBody(){{const r=document.createRange();r.selectNodeContents(document.getElementById('body'));const s=getSelection();s.removeAllRanges();s.addRange(r);return s;}}
function copyRendered(){{const s=selectBody();const ok=document.execCommand('copy');s.removeAllRanges();report(ok,'본문을 복사했습니다. 에디터 본문에 붙여넣으세요.');}}
function copySource(){{const t=document.createElement('textarea');t.value=document.getElementById('body').innerHTML;document.body.appendChild(t);t.select();const ok=document.execCommand('copy');t.remove();report(ok,'HTML을 복사했습니다. 에디터를 HTML 모드로 바꾼 뒤 붙여넣으세요.');}}
function report(ok,msg){{document.getElementById('done').textContent=ok?msg:'복사에 실패했습니다. 본문을 직접 선택해 복사하세요.';}}
</script>
</body></html>
"""

TISTORY_CSS = """#body{font-size:16px;line-height:1.8;color:#333}
#body h2{font-size:22px;margin:40px 0 12px} #body h3{font-size:18px;margin:28px 0 10px}
#body p{margin:0 0 18px} #body figure{margin:24px 0;text-align:center} #body img{max-width:100%}
#body figcaption{font-size:13px;color:#888;margin-top:6px}
#body blockquote{margin:0 0 18px;padding:12px 18px;border-left:4px solid #bbb;background:#f7f7f7}
#body blockquote p{margin:4px 0} #body small{color:#888}"""


def render_page(platform: str, title: str, category: str, tags: str, notes: str, buttons: str,
                body: str, extra_css: str = "") -> str:
    return PAGE.format(page_title=html.escape(f"{platform} 업로드 · {title}"), platform=platform,
                       title=html.escape(title), category=html.escape(category), tags=html.escape(tags),
                       notes=notes, buttons=buttons, body=body, extra_css=extra_css)


def build(folder: Path, category: str) -> dict:
    md = (folder / "final.md").read_text(encoding="utf-8")
    problems = []
    if "[IMAGE :" in md:
        problems.append("final.md에 [IMAGE : 마커가 남아 있다")
    blocks = parse(md)
    title = next((b.text for b in blocks if b.kind == "title"), "")
    if not title:
        problems.append("제목(# 줄)이 없다")
    images = [b.src for b in blocks if b.kind == "image"]
    missing = [s for s in images if not (folder / s).is_file()]
    problems += [f"이미지 파일 없음: {s}" for s in missing]
    thumb = "images/thumbnail.png" if (folder / "images/thumbnail.png").is_file() else None
    if not thumb:
        problems.append("images/thumbnail.png가 없다")
    hashtags = next((b.text for b in blocks if b.kind == "hashtags"), "")
    words = [t.lstrip("#") for t in hashtags.split()]
    if problems and missing:
        return {"ok": False, "problems": problems}

    naver_notes = ("<dt>대표 이미지</dt><dd>이 파일 본문에는 <b>들어 있지 않습니다</b>(네이버 본문 5MB 제한). "
                   "images/thumbnail.png 또는 직접 만든 이미지를 에디터에서 직접 넣고 대표로 지정합니다.</dd>"
                   "<dt>올리는 순서</dt><dd>네이버에 먼저 올리고 티스토리는 나중에 올립니다.</dd>")
    naver_html = naver_body(blocks, folder)
    naver_bytes = len(naver_html.encode("utf-8"))
    if naver_bytes > NAVER_BODY_LIMIT:
        problems.append(f"네이버 본문이 {naver_bytes:,}바이트로 5MB 제한 근처({NAVER_BODY_LIMIT:,}바이트 초과)다. 본문 이미지를 줄여라")
    naver = render_page("네이버 블로그", title, category, " ".join(f"#{w}" for w in words), naver_notes,
                        '<button onclick="copyRendered()">본문 복사</button>', naver_html)
    tistory_notes = ("<dt>대표 이미지</dt><dd>본문 맨 위 이미지를 대표이미지로 지정합니다.</dd>"
                     "<dt>붙여넣기</dt><dd>HTML 복사 → 에디터 오른쪽 위 모드를 HTML로 바꾸고 붙여넣기 (글꼴·줄바꿈이 가장 정확합니다). "
                     "기본 모드에 붙여넣으려면 본문 복사를 씁니다.</dd>"
                     "<dt>올리는 순서</dt><dd>네이버에 먼저 올린 뒤 올립니다.</dd>")
    tistory = render_page("티스토리", title, category, ", ".join(words), tistory_notes,
                          '<button onclick="copySource()">HTML 복사</button><button onclick="copyRendered()">본문 복사</button>',
                          tistory_body(blocks, folder, thumb, title), TISTORY_CSS)
    (folder / NAVER_FILE).write_text(naver, encoding="utf-8")
    (folder / TISTORY_FILE).write_text(tistory, encoding="utf-8")
    cards = load_cards(folder)
    card_images = sum(1 for b in blocks if b.kind == "related" for _, u in b.rows
                      if cards.get(u, {}).get("image") and (folder / cards[u]["image"]).is_file())
    page_problems, checks = verify_pages(naver, tistory, len(images), bool(thumb), title, card_images)
    problems += page_problems
    used = images + ([thumb] if thumb else [])
    jpeg_images = [s for s in dict.fromkeys(used) if _encoded((folder / s).resolve())[0] == "image/jpeg"]

    n_bold = len(re.findall(r"\*\*(.+?)\*\*", md))
    return {"ok": not problems, "problems": problems, "title": title, "category": category,
            "images": len(images) + (1 if thumb else 0), "naver_body_bytes": naver_bytes,
            "checks": {**checks, "card_images": card_images}, "jpeg_images": jpeg_images,
            "bold": n_bold, "tags": words,
            "files": [str(folder / NAVER_FILE), str(folder / TISTORY_FILE)]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--category", required=True, choices=CATEGORIES + tuple(LEGACY_CATEGORIES))
    args = parser.parse_args()
    if not (args.folder / "final.md").is_file():
        print(f"final.md가 없다: {args.folder}", file=sys.stderr)
        return 2
    report = build(args.folder, canonical_category(args.category))
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
