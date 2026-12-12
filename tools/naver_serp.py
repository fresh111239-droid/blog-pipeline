"""Print the top Naver blog search results (title, blog name) for a query.

Usage: python tools/naver_serp.py "넥쏘 수소차" ["다른 검색어" ...] [--top 10] [--json]

Used before writing a post to see which search words readers use for the topic
(spelling variants, 의도어 like 조건·가격·전망, how top titles are built).
The output is KEYWORD / INTENT reference only. Do not copy titles or sentences.
Results are a one-time, non-personalized snapshot; Naver does not publish its
ranking factors, so treat patterns as observations, not rules.
"""
import argparse
import json
import sys
import time
import urllib.parse
from pathlib import Path

from playwright.sync_api import sync_playwright

PREINSTALLED_CHROMIUM = Path("/opt/pw-browsers/chromium")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124 Safari/537.36")
JS = """()=>{
 const out=[];let cur=null;const seen={};
 document.querySelectorAll('a[href*="blog.naver.com"]').forEach(a=>{
   const m=a.href.match(/blog\\.naver\\.com\\/([^\\/?#]+)(?:\\/(\\d+))?/); if(!m) return;
   const t=a.innerText.replace(/\\n?새 창 열림/g,'').trim();
   if(!m[2]){ cur={id:m[1],name:t}; return;}
   const key=m[1]+'/'+m[2];
   if(!seen[key]){ if(t.length<6) return;
     seen[key]={rank:out.length+1,blog:m[1],blogname:(cur&&cur.id==m[1])?cur.name:'',post:m[2],title:t}; out.push(seen[key]); }
 });
 return out;}"""


def fetch(page, query, top):
    url = ("https://search.naver.com/search.naver?ssc=tab.blog.all&sm=tab_opt&query="
           + urllib.parse.quote(query))
    page.goto(url, wait_until="domcontentloaded", timeout=40000)
    page.wait_for_timeout(2500)
    for _ in range(2):
        page.mouse.wheel(0, 3000)
        page.wait_for_timeout(1000)
    return page.evaluate(JS)[:top]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("queries", nargs="+")
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    result = {}
    with sync_playwright() as p:
        kw = {"args": ["--no-sandbox"]}
        if PREINSTALLED_CHROMIUM.exists():
            kw["executable_path"] = str(PREINSTALLED_CHROMIUM)
        browser = p.chromium.launch(**kw)
        page = browser.new_context(locale="ko-KR", user_agent=UA).new_page()
        for i, q in enumerate(args.queries):
            if i:
                time.sleep(3)  # be polite: a few requests, not a crawl
            try:
                result[q] = fetch(page, q, args.top)
            except Exception as exc:  # noqa: BLE001
                result[q] = {"error": str(exc)}
        browser.close()
    if args.json:
        json.dump(result, sys.stdout, ensure_ascii=False, indent=1)
        return
    for q, items in result.items():
        print(f"## {q}")
        if isinstance(items, dict):
            print("  error:", items["error"])
            continue
        for r in items:
            print(f"  {r['rank']:>2}. {r['title']}  [{r['blogname']}]")


if __name__ == "__main__":
    main()
