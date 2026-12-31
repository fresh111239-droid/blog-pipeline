"""Index of our own published Naver posts, used to link related earlier posts at the end of a new one.

Usage:
  python tools/blog_index.py refresh                       # read both blogs' RSS into data/post-index.json
  python tools/blog_index.py related KEYWORDS_JSON --category 게임 [--title "초안 제목"] [--limit 2]

`related` picks earlier posts of the SAME blog (moneyindex or 그게 좀 궁금해서, chosen by category) that
share at least two words with the new post's keywords (up to 3). When none share enough words it falls back to
the newest posts of the SAME CATEGORY (up to 3, 2026-12-17), writes them to keywords.json as
`related: [{"title", "url"}]` and prints them. The writer then adds the plain `[title](url)` lines (no lead-in phrase)
(style-guide 8-4-1) and post_stats checks that every listed link is in the draft.
If the RSS cannot be read and there is no cache, `related` is empty and the post goes without links.
"""
import argparse
import html
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_upload import CATEGORIES, canonical_category  # noqa: E402
from term_analysis import known_stems, squash, tokenize  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "post-index.json"
ECONOMY = CATEGORIES[:5]  # 국내경제, 해외경제, 암호화폐, 부동산, 대출 / 정책
BLOGS = {
    "moneyindex": "econote-333",
    "그게 좀 궁금해서": "justcurious333",
}
UA = "Mozilla/5.0 (compatible; blog-pipeline related-post index)"
MIN_SHARED = 2
CONTAINS_MIN = 3  # one word may sit inside another ("수소" in "수소차") only if it has 3+ characters


def blog_for(category: str) -> str:
    """Economy categories live on moneyindex, everything else on 그게 좀 궁금해서."""
    return "moneyindex" if canonical_category(category) in ECONOMY else "그게 좀 궁금해서"


def post_url(guid: str) -> str:
    match = re.search(r"blog\.naver\.com/([^/?#]+)/(\d+)", guid)
    return f"https://blog.naver.com/{match.group(1)}/{match.group(2)}" if match else guid.split("?")[0]


def plain(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text))).strip()


def parse_rss(xml: str) -> list[dict]:
    """Posts of a Naver blog RSS feed, newest first as the feed lists them."""
    posts = []
    for item in ET.fromstring(xml).iter("item"):
        def field(name: str) -> str:
            node = item.find(name)
            return (node.text or "").strip() if node is not None else ""

        published = field("pubDate")
        try:
            published = parsedate_to_datetime(published).isoformat()
        except (TypeError, ValueError):
            pass
        posts.append({
            "title": field("title"),
            "url": post_url(field("guid") or field("link")),
            "category": field("category"),
            "tags": [t.strip() for t in field("tag").split(",") if t.strip()],
            "published": published,
            "summary": plain(field("description"))[:200],
        })
    return posts


def fetch_rss(blog_id: str) -> list[dict]:
    request = urllib.request.Request(f"https://rss.blog.naver.com/{blog_id}.xml", headers={"User-Agent": UA})
    with urllib.request.urlopen(request, timeout=20) as response:
        return parse_rss(response.read().decode("utf-8", "replace"))


def load_cache(path: Path = CACHE) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"fetched": None, "blogs": {}}


def refresh(path: Path = CACHE, fetch=fetch_rss) -> dict:
    """Read every blog's feed; a blog whose feed fails keeps its cached posts."""
    old = load_cache(path)
    kst = timezone(timedelta(hours=9))
    index = {"fetched": datetime.now(kst).strftime("%Y-%m-%d %H:%M KST"), "blogs": {}, "errors": {}}
    for name, blog_id in BLOGS.items():
        try:
            posts = fetch(blog_id)
        except Exception as exc:  # noqa: BLE001  (network, XML: fall back to the cache)
            index["errors"][name] = str(exc)
            posts = old.get("blogs", {}).get(name, {}).get("posts", [])
        index["blogs"][name] = {"id": blog_id, "posts": posts}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    return index


def matches(a: str, b: str) -> bool:
    """Same word, or one contains the other (spacing and case ignored; short words must match fully)."""
    a, b = squash(a), squash(b)
    if a == b:
        return True
    short, long_ = sorted((a, b), key=len)
    return len(short) >= CONTAINS_MIN and short in long_


def post_terms(post: dict) -> list[str]:
    texts = [post["title"]] + post.get("tags", [])
    known = known_stems(texts)
    return list(dict.fromkeys(t for text in texts for t in tokenize(text, known)))


def shared_terms(wanted: list[str], post: dict) -> list[str]:
    have = post_terms(post)
    return [w for w in wanted if any(matches(w, h) for h in have)]


def related_posts(posts: list[dict], words: list[str], category: str = "", exclude: tuple = (),
                  limit: int = 3) -> list[dict]:
    """Earlier posts sharing at least MIN_SHARED words with `words`, best match first (ties: newest)."""
    known = known_stems(words)
    wanted = list(dict.fromkeys(t for w in words for t in tokenize(w, known)))
    scored = []
    for post in posts:
        if post["url"] in exclude:
            continue
        shared = shared_terms(wanted, post)
        if len(shared) >= MIN_SHARED:
            bonus = 1 if category and post.get("category") == canonical_category(category) else 0
            scored.append((len(shared) + bonus, post["published"], post, shared))
    scored.sort(key=lambda s: (s[0], s[1]), reverse=True)
    return [{"title": p["title"], "url": p["url"], "shared": shared} for _, _, p, shared in scored[:limit]]


def category_key(name: str) -> str:
    """Category names compared without spaces, slashes and dots ('대출 / 정책' == '대출·정책')."""
    return re.sub(r"[\s/·.]", "", name or "")


def category_posts(posts: list[dict], category: str, exclude: tuple = (), limit: int = 3) -> list[dict]:
    """Newest posts of the same category, used when no earlier post is related by words."""
    wanted = category_key(category)
    same = [p for p in posts if p["url"] not in exclude and category_key(p.get("category", "")) == wanted]
    same.sort(key=lambda p: p["published"], reverse=True)
    return [{"title": p["title"], "url": p["url"], "shared": []} for p in same[:limit]]


TITLE_DATE_RE = re.compile(
    r"(?:(?P<y>20\d{2})년\s*)?(?:(?P<m>1[0-2]|0?[1-9])월\s*)?(?<![\d.])(?P<d>3[01]|[12]\d|0?[1-9])일(?!\s*(?:이내|동안|간|만에|째))")  # "30일 이내"는 기간
YEAR_ROLL_DAYS = 60  # 12월에 쓴 글의 "1월 13일"은 다음 해 1월 13일로 본다


def title_dates(post: dict) -> list:
    """Dates written in a post title ("12월 15일 발표", "2027년 1월 13일", "12월 11일·18일·25일").
    A bare "N일" takes the month written before it; a title without a year takes the year it was
    published, or the next year if that date would fall well before publishing."""
    try:
        published = datetime.fromisoformat(post.get("published", "")).date()
    except ValueError:
        published = None
    found, year, month, explicit_year = [], None, None, False
    for m in TITLE_DATE_RE.finditer(post.get("title", "")):
        if m.group("y"):
            year, explicit_year = int(m.group("y")), True
        if m.group("m"):
            month = int(m.group("m"))
        if month is None:
            continue  # "30일 이내"처럼 앞에 월이 없는 날짜는 읽지 않는다
        base = year if year else (published.year if published else None)
        if base is None:
            continue
        try:
            when = datetime(base, month, int(m.group("d"))).date()
        except ValueError:
            continue
        if not explicit_year and published and when < published - timedelta(days=YEAR_ROLL_DAYS):
            when = when.replace(year=base + 1)
        found.append(when)
    return found


def drop_past(posts: list[dict], today) -> list[dict]:
    """Leave out posts whose title dates have all passed (2026-12-23 사용자 지시: 지난 일정 글은
    관련 글로 보여 주지 않는다). A title still naming today or a later day is kept
    ("12월 18일 시작·1월 5일 종료" stays until 1월 5일)."""
    return [p for p in posts if not (dates := title_dates(p)) or max(dates) >= today]


def same_topic(posts: list[dict], main: str) -> list[dict]:
    """Posts whose title already holds every word of the main keyword: the new post would compete with them."""
    words = [w for w in re.split(r"\s+", main.strip()) if w]
    return [p for p in posts if words and all(squash(w) in squash(p["title"]) for w in words)]


def cmd_related(args) -> int:
    path = Path(args.keywords)
    try:
        keywords = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"cannot read {path}: {exc}", file=sys.stderr)
        return 2
    index = refresh()
    blog = blog_for(args.category)
    all_posts = index["blogs"][blog]["posts"]
    today = datetime.now(timezone(timedelta(hours=9))).date()
    posts = drop_past(all_posts, today)
    words = [keywords.get("main", "")] + list(keywords.get("subs", [])) + list(keywords.get("common", []))
    if args.title:
        words.append(args.title)
    found = related_posts(posts, [w for w in words if w], args.category, limit=args.limit)
    by_category = False
    if not found:
        found = category_posts(posts, args.category, limit=args.limit)
        by_category = bool(found)
    keywords["related"] = [{"title": f["title"], "url": f["url"]} for f in found]
    path.write_text(json.dumps(keywords, ensure_ascii=False, indent=1), encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    print(f"블로그: {blog} (글 {len(all_posts)}개, 지난 일정 글 {len(all_posts) - len(posts)}개 제외, 조회 {index['fetched']})", *(f"오류: {e}" for e in index["errors"].values()))
    for f in found:
        reason = f"겹친 말: {', '.join(f['shared'])}" if f["shared"] else f"같은 카테고리({args.category})"
        print(f"- {f['title']}\n  {f['url']}  ({reason})")
    for p in same_topic(all_posts, keywords.get("main", "")):
        print(f"같은 키워드의 지난 글: {p['title']} ({p['published'][:10]}) {p['url']}")
    if by_category:
        print("연관 글이 없어 같은 카테고리 최신 글로 대신했다")
    if not found:
        print("관련 글 없음: 글에 관련 글 줄을 넣지 않는다")
    return 0


SERIES_MIN = 3
GENERIC_TERMS = {"가격", "차이", "신청", "조건", "한국시간", "공개일", "사용법", "일정", "발표", "기준", "계산",
                 "한도", "방법", "이유", "대상", "지원", "출시일", "미국", "국내", "2026년", "2027년", "12월", "1월"}


def series(posts: list[dict], minimum: int = SERIES_MIN) -> list[dict]:
    """Subjects several posts share (title words and tags): candidates for one overview post that
    links them all. Words that fit any subject are left out; a group whose posts all sit in a
    bigger group is dropped."""
    groups: dict[str, list[dict]] = {}
    for post in posts:
        for term in post_terms(post):
            if len(squash(term)) >= 2 and term not in GENERIC_TERMS and not re.fullmatch(r"[\d.,년월일원%]+", term):
                groups.setdefault(squash(term), []).append({"term": term, "post": post})
    kept: list[dict] = []
    for members in sorted(groups.values(), key=len, reverse=True):
        urls = {m["post"]["url"] for m in members}
        if len(urls) < minimum or any(urls <= k["urls"] for k in kept):
            continue
        kept.append({"term": members[0]["term"], "urls": urls,
                     "posts": [{"title": m["post"]["title"], "url": m["post"]["url"]} for m in members]})
    return kept


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("refresh")
    group = sub.add_parser("series", help="subjects with several posts, for an overview post")
    group.add_argument("--top", type=int, default=3)
    related = sub.add_parser("related")
    related.add_argument("keywords", help="keywords.json of the new post")
    related.add_argument("--category", required=True)
    related.add_argument("--title", default="")
    related.add_argument("--limit", type=int, default=3)
    args = parser.parse_args()
    if args.command == "refresh":
        sys.stdout.reconfigure(encoding="utf-8")
        index = refresh()
        for name, blog in index["blogs"].items():
            print(f"{name}: 글 {len(blog['posts'])}개")
        for name, err in index["errors"].items():
            print(f"{name} 오류: {err}")
        return 0
    if args.command == "series":
        sys.stdout.reconfigure(encoding="utf-8")
        for name, blog in refresh()["blogs"].items():
            print(f"## {name}")
            for s in series(blog["posts"])[:args.top]:
                print(f"- {s['term']} ({len(s['posts'])}개): " + " / ".join(p["title"][:24] for p in s["posts"][:6]))
        return 0
    return cmd_related(args)


if __name__ == "__main__":
    sys.exit(main())
