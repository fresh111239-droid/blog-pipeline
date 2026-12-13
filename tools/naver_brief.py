"""Snapshot of what Naver shows for a query: the AI 브리핑 and the top blog titles.

Usage: python tools/naver_brief.py "넥쏘 주행거리" ["다른 검색어" ...] [--top 10] [--out ai_brief.json]

For each query it records
  - the AI 브리핑 (headline sentence, section headings, cited sources), or null when Naver shows none,
  - the top blog titles (same search as naver_serp.py),
  - common_terms: words that at least 3 top titles share (minus the query's own words),
  - brief_terms: words the AI 브리핑 uses in its headings (what readers are shown they want to know).
The orchestrator picks `main`, `subs`, `common` and `brief` for keywords.json from this (seo-guide 4-4).
Everything here is a one-time, non-personalized snapshot of third-party text: use it for KEYWORDS and
reader intents only. Never copy its sentences or numbers into a post; facts come from research.md.
"""
import argparse
import json
import re
import sys
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from term_analysis import common_terms, heading_terms  # noqa: E402

OWN_BLOGS = {"econote-333": "moneyindex", "justcurious333": "그게 좀 궁금해서"}
SOURCES_LINE_RE = re.compile(r"^출처\s*\d+건")
CHIP_COUNT_RE = re.compile(r"^\+\d+$")
SENTENCE_END = (".", "다", "요", "?", "!")
HEADING_MAX_CHARS = 25
HEADING_MAX_WORDS = 6
UI_NOISE = {"새 창 열림", "펼쳐서 더보기", "전체보기", "네이버 블로그", "news"}
CARD_LABELS = {"새 창 열림", "네이버 블로그", "news"}  # not part of a source's name or title

BRIEF_JS = """()=>{
  const h=[...document.querySelectorAll('h2,h3,strong,span')].find(e=>e.children.length===0 && /^AI 브리핑$/.test(e.textContent.trim()));
  if(!h) return null;
  let n=h; while(n.parentElement && n.innerText.length < 80) n=n.parentElement;
  return {text:n.innerText, links:[...n.querySelectorAll('a')].filter(a=>a.innerText.trim()).map(a=>[a.innerText.trim(), a.href])};
}"""


def drop_source_chips(lines: list[str]) -> list[str]:
    """Remove the "<site name> / +N" chips Naver puts after each sentence."""
    out = []
    for line in lines:
        if CHIP_COUNT_RE.match(line):
            if out and len(out[-1]) <= 12 and not out[-1].endswith(SENTENCE_END):
                out.pop()
            continue
        out.append(line)
    return out


def is_heading(line: str) -> bool:
    return (not line.endswith(SENTENCE_END) and ":" not in line and "\t" not in line   # tab = table row
            and len(line) <= HEADING_MAX_CHARS and len(line.split()) <= HEADING_MAX_WORDS
            and len(re.findall(r"[가-힣A-Za-z0-9]", line)) >= 2 and line not in UI_NOISE)


def source_names(lines: list[str]) -> set[str]:
    """Site or blog names on the source cards ("VLSI Korea", "귀폭섭이"): the first line of each card."""
    names, card = set(), []
    for line in lines:
        if line == "새 창 열림":
            if len(card) >= 2:
                names.add(card[0])
            card = []
        else:
            card.append(line)
    return names


def parse_source(link_text: str, href: str) -> dict | None:
    lines = [ln.strip() for ln in link_text.splitlines() if ln.strip() and ln.strip() not in CARD_LABELS]
    if not lines:
        return None
    match = re.search(r"blog\.naver\.com/([^/?#]+)/(\d+)", href)
    source = {"title": lines[-1], "url": href.split("?")[0] if match else href}
    if match:
        source.update(kind="blog", blog=match.group(1), post=match.group(2),
                      own=match.group(1) in OWN_BLOGS, url=f"https://blog.naver.com/{match.group(1)}/{match.group(2)}")
    else:
        source["kind"] = "other"
    return source


def parse_brief(text: str, links: list[list[str]]) -> dict:
    """Turn the visible text of the AI 브리핑 box into headline, headings and sources."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if lines and lines[0] == "AI 브리핑":
        lines = lines[1:]
    # The answer ends at the source list or at the first inline link/ad card ("새 창 열림").
    cut = next((i for i, ln in enumerate(lines) if SOURCES_LINE_RE.match(ln) or ln == "새 창 열림"), len(lines))
    names = source_names(lines[cut + 1:])
    answer = [ln for ln in drop_source_chips(lines[:cut]) if ln not in UI_NOISE and ln not in names]
    headline = answer[0] if answer else ""
    headings = [ln for ln in answer[1:] if is_heading(ln)]
    sources = unique_sources(parse_source(t, h) for t, h in links if "ader.naver.com" not in h)
    return {"headline": headline, "headings": headings, "body": [ln for ln in answer[1:] if ln not in headings],
            "sources": sources}


def unique_sources(candidates) -> list[dict]:
    """Keep each cited page once; drop the search page's own "#" links."""
    seen: dict[str, dict] = {}
    for source in candidates:
        if source and not source["url"].startswith("https://search.naver.com/"):
            seen.setdefault(source["url"], source)
    return list(seen.values())


def read_brief(page, query: str) -> dict | None:
    page.goto("https://search.naver.com/search.naver?query=" + urllib.parse.quote(query),
              wait_until="domcontentloaded", timeout=40000)
    page.wait_for_timeout(4000)
    raw = page.evaluate(BRIEF_JS)
    if raw is None:
        return None
    more = page.get_by_text("펼쳐서 더보기", exact=True)
    if more.count():  # the box is folded: open it to see the cited sources
        try:
            more.first.click(timeout=3000)
            page.wait_for_timeout(1500)
            raw = page.evaluate(BRIEF_JS) or raw
        except Exception:  # noqa: BLE001  (folded box is still useful without the source list)
            pass
    return parse_brief(raw["text"], raw["links"])


def analyse(query: str, brief: dict | None, top_titles: list[str]) -> dict:
    heads = brief["headings"] if brief else []
    return {
        "query": query,
        "brief": brief,
        "top_titles": top_titles,
        "common_terms": [[t, n] for t, n in common_terms(top_titles, [query])],
        "brief_terms": heading_terms(heads, [query]),
    }


def collect(queries: list[str], top: int) -> dict:
    from playwright.sync_api import sync_playwright
    import naver_serp

    kst = timezone(timedelta(hours=9))
    result = {"fetched": datetime.now(kst).strftime("%Y-%m-%d %H:%M KST"), "queries": {}}
    with sync_playwright() as p:
        kw = {"args": ["--no-sandbox"]}
        if naver_serp.PREINSTALLED_CHROMIUM.exists():
            kw["executable_path"] = str(naver_serp.PREINSTALLED_CHROMIUM)
        browser = p.chromium.launch(**kw)
        page = browser.new_context(locale="ko-KR", user_agent=naver_serp.UA).new_page()
        for i, query in enumerate(queries):
            if i:
                time.sleep(3)  # a few requests, not a crawl
            try:
                brief = read_brief(page, query)
                time.sleep(2)
                titles = [r["title"] for r in naver_serp.fetch(page, query, top)]
                result["queries"][query] = analyse(query, brief, titles)
            except Exception as exc:  # noqa: BLE001
                result["queries"][query] = {"query": query, "error": str(exc)}
        browser.close()
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("queries", nargs="+")
    parser.add_argument("--top", type=int, default=10)
    parser.add_argument("--out", help="write the full snapshot as JSON here (ai_brief.json)")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    result = collect(args.queries, args.top)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    for query, item in result["queries"].items():
        print(f"## {query}")
        if "error" in item:
            print("  error:", item["error"])
            continue
        brief = item["brief"]
        print("  AI 브리핑:", brief["headline"] if brief else "없음")
        if brief:
            print("  소제목:", " / ".join(brief["headings"]) or "-")
            cited = [("★내 글 " if s.get("own") else "") + s["title"] for s in brief["sources"]]
            print("  인용 출처:", " | ".join(cited) or "-")
        print("  공통어(상위 제목):", ", ".join(f"{t}({n})" for t, n in item["common_terms"]) or "-")
        print("  브리핑 소제목 단어:", ", ".join(item["brief_terms"]) or "-")
    return 0


if __name__ == "__main__":
    sys.exit(main())
