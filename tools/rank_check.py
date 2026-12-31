"""Check whether our published posts can be found in Naver blog search.

Usage: python tools/rank_check.py [--days 2 7] [--limit 10] [--json]

For every post published exactly N days ago (KST, both blogs' RSS) it asks two things:
  검색됨  title + blog name; when that finds nothing, the title in quotes. Found by either -> indexed.
          Quotes alone are not enough: on 2026-12-31 three indexed posts were absent from the quoted
          search and came first or second with the blog name added.
  순위    the main keyword (first words of the title) -> position within the top 30.
The two are different problems: a missing post needs a check of the post itself, a low rank does not.
A page that shows neither results nor the "no result" notice is reported as 확인 실패, never as missing.
One browser, one request at a time with a pause. Results are one-time snapshots, not a ranking guarantee.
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

import blog_index  # noqa: E402
import naver_serp  # noqa: E402

KST = timezone(timedelta(hours=9))
PAUSE = 1.5
NO_RESULT = "검색결과가 없습니다"
TOP = 30
KEYWORD_WORDS = 3


def lead_keyword(title: str) -> str:
    """What a reader would type: the first three words of the part before the comma or question mark.
    The whole part can be a sentence nobody searches for, which would rank high and mean nothing."""
    return " ".join(re.split(r",(?!\d)|[?:]", title, maxsplit=1)[0].split()[:KEYWORD_WORDS])


def pick(posts: list[dict], days: list[int], today) -> list[dict]:
    """Posts published exactly one of `days` days before `today`."""
    wanted = {today - timedelta(days=d) for d in days}
    return [p for p in posts if p.get("published") and datetime.fromisoformat(p["published"]).date() in wanted]


def interleave(groups: list[list]) -> list:
    """One from each group in turn, so that a limit never leaves a whole blog or day unchecked."""
    longest = max(map(len, groups), default=0)
    return [group[i] for i in range(longest) for group in groups if i < len(group)]


def judge_indexed(results: list[dict], no_result: bool, post_no: str) -> bool | None:
    """True: found, False: missing, None: the page could not be read."""
    if any(r["post"] == post_no for r in results):
        return True
    return False if results or no_result else None


def rank_of(results: list[dict], post_no: str) -> int | None:
    return next((i for i, r in enumerate(results, 1) if r["post"] == post_no), None)


def search(page, query: str) -> tuple[list[dict], bool]:
    page.goto("https://search.naver.com/search.naver?ssc=tab.blog.all&sm=tab_opt&query="
              + urllib.parse.quote(query), wait_until="domcontentloaded", timeout=20000)
    page.wait_for_timeout(1200)
    shown = page.evaluate("(document.querySelector('input[name=query]') || {}).value || ''")
    if blog_index.squash(shown) != blog_index.squash(query):
        return [], False  # not the page we asked for: unreadable, never a verdict
    return page.evaluate(naver_serp.JS)[:TOP], NO_RESULT in page.content()


def check(page, post: dict, blog_name: str, pause: float = PAUSE) -> dict:
    number = post["url"].rsplit("/", 1)[-1]
    keyword = lead_keyword(post["title"])
    row = {"title": post["title"], "url": post["url"], "published": post["published"][:10],
           "keyword": keyword, "indexed": None, "rank": None, "error": None}
    try:
        verdicts = []
        for query in (f"{post['title']} {blog_name}", f'"{post["title"]}"'):
            verdicts.append(judge_indexed(*search(page, query), number))
            time.sleep(pause)
            if verdicts[-1]:
                break
        row["indexed"] = True if True in verdicts else None if None in verdicts else False
        found, empty = search(page, keyword)
        row["rank"] = rank_of(found, number)
        if row["rank"]:
            # One run on 2026-12-31 showed five top-10 ranks that three other runs did not. A rank
            # is rare here, so measure it again and keep it only when both readings agree on top 30.
            time.sleep(pause)
            again = rank_of(search(page, keyword)[0], number)
            row["indexed"] = True
            row["rank"] = max(row["rank"], again) if again else None
            if not again:
                row["error"] = "두 번 잰 순위가 달랐다"
        if not found and not empty:
            row["error"] = "키워드 화면을 읽지 못했다"
        time.sleep(pause)
    except Exception as exc:  # noqa: BLE001  (network, timeout: this post is 확인 실패)
        row["error"] = str(exc).splitlines()[0][:120]
    return row


def summary(rows: list[dict]) -> dict:
    return {"checked": len(rows), "indexed": sum(r["indexed"] is True for r in rows),
            "missing": sum(r["indexed"] is False for r in rows),
            "failed": sum(r["indexed"] is None or bool(r["error"]) for r in rows),
            "top10": sum(bool(r["rank"]) and r["rank"] <= 10 for r in rows),
            "top30": sum(bool(r["rank"]) for r in rows)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, nargs="+", default=[2, 7])
    parser.add_argument("--limit", type=int, default=10, help="posts to check in total")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    from playwright.sync_api import sync_playwright
    today = datetime.now(KST).date()
    index = blog_index.refresh()
    targets = interleave([[(name, p) for p in pick(blog["posts"], [day], today)]
                          for day in args.days for name, blog in index["blogs"].items()])
    rows = []
    with sync_playwright() as p:
        options = {"args": ["--no-sandbox"]}
        if naver_serp.PREINSTALLED_CHROMIUM.exists():
            options["executable_path"] = str(naver_serp.PREINSTALLED_CHROMIUM)
        browser = p.chromium.launch(**options)
        page = browser.new_context(locale="ko-KR", user_agent=naver_serp.UA).new_page()
        for name, post in targets[:args.limit]:
            rows.append({"blog": name, **check(page, post, name)})
        browser.close()
    total = {**summary(rows), "skipped": max(0, len(targets) - args.limit), "feed_errors": index["errors"]}
    if args.json:
        print(json.dumps({"summary": total, "posts": rows}, ensure_ascii=False, indent=1))
        return 0
    print("| 블로그 | 발행일 | 글 | 검색됨 | 순위(키워드) |\n|---|---|---|---|---|")
    for r in rows:
        state = {True: "예", False: "안 나옴", None: "확인 실패"}[r["indexed"]]
        rank = f"{r['rank']}위" if r["rank"] else ("확인 실패" if r["error"] else f"{TOP}위 밖")
        print(f"| {r['blog']} | {r['published']} | [{r['title'][:32]}]({r['url']}) | {state} | {rank} ({r['keyword']}) |")
    print(f"\n확인 {total['checked']}개: 검색됨 {total['indexed']}, 안 나옴 {total['missing']}, 확인 실패 {total['failed']}, "
          f"10위 안 {total['top10']}, 30위 안 {total['top30']}")
    if total["skipped"] or total["feed_errors"]:
        print(f"확인하지 않은 글 {total['skipped']}개, RSS 오류 {total['feed_errors'] or '없음'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
