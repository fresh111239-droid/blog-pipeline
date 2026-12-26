"""Post the day's Instagram set (made by insta_pack.py) to Instagram. Runs in GitHub Actions.

    python tools/insta_publish.py insta/2026-12-24/manifest.json --sha <commit of the insta branch> [--dry-run]
    python tools/insta_publish.py --refresh-token-out "$RUNNER_TEMP/token"

Uses the Instagram content publishing API (graph.instagram.com or graph.facebook.com): one container per slide
(is_carousel_item), a CAROUSEL container, then media_publish. Images are read by Instagram from
raw.githubusercontent.com at the given commit, so the branch must be in this public repository.

Environment: IG_USER_ID, IG_ACCESS_TOKEN (GitHub secrets), GITHUB_REPOSITORY.
State: `posted.json` next to the manifest records what was posted, so each post goes up once.
Scheduled runs (hourly, KST 09~21시) post one post with --count 1 --min-gap 55: nothing goes up
until 55 minutes have passed since the account's latest post (read from Instagram), so missed or
bunched-up GitHub runs never make a burst (Instagram blocked the account after a burst, 2026-12-24).
Without --count, a run posts ceil(remaining / slots left) of the old KST 09·11·13·15·17·19시 slots.
The token never goes into a URL that is printed; it is sent as a Bearer header.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

# IG_API_HOST: graph.instagram.com (Instagram Login token) or graph.facebook.com (unified /
# Facebook Login, e.g. a never-expiring system user token). The media/carousel/media_publish calls
# are the same on both. Unversioned calls use the app's default API version; IG_API_VERSION pins one.
HOST = os.environ.get("IG_API_HOST") or "graph.instagram.com"
API = f"https://{HOST}" + (f"/{os.environ['IG_API_VERSION']}" if os.environ.get("IG_API_VERSION") else "")
REFRESH_URL = "https://graph.instagram.com/refresh_access_token"
RAW = "https://raw.githubusercontent.com"
SLOTS_KST = (9, 11, 13, 15, 17, 19)
MAX_ATTEMPTS = 2
FIRST_WAIT = 8      # image containers are usually ready within seconds
POLL_SECONDS = 30
AI_LABEL = {"is_ai_generated": "true"}  # Instagram "AI info" label on every post (2026-12-26)
POLL_TRIES = 10     # 5 minutes, as the docs recommend at most
USAGE_STOP = 75     # stop a run when Meta reports this % of the app's hourly call budget used
RATE_LIMIT_CODES = ('"code":4,', '"code":17,', '"code":32,', '"code":613,')
LAST_USAGE: dict = {}
KST = timezone(timedelta(hours=9))


class PublishError(RuntimeError):
    pass


def is_rate_limit(message: str) -> bool:
    """Meta's call-budget errors: the post itself is fine, so these never count as an attempt."""
    return "request limit" in message or any(code in message for code in RATE_LIMIT_CODES)


def usage_percent() -> int:
    return max((int(v) for v in LAST_USAGE.values() if isinstance(v, (int, float))), default=0)


def load_state(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"posted": {}, "failed": {}}


def pending(manifest: dict, state: dict) -> list[dict]:
    posted, failed = state.get("posted", {}), state.get("failed", {})
    return [p for p in manifest["posts"]
            if p["id"] not in posted and failed.get(p["id"], {}).get("attempts", 0) < MAX_ATTEMPTS]


def count_failure(state: dict, post_id: str, error: str) -> None:
    entry = state.setdefault("failed", {}).setdefault(post_id, {"attempts": 0})
    entry["error"] = error[:400]
    if not is_rate_limit(error):
        entry["attempts"] += 1


def slots_left(now: datetime) -> int:
    """Slots still to come today including the current one (a run late in the hour still counts)."""
    return max(1, sum(1 for h in SLOTS_KST if h >= now.astimezone(KST).hour))


def how_many(remaining: int, now: datetime) -> int:
    return min(remaining, math.ceil(remaining / slots_left(now))) if remaining else 0


def image_url(repo: str, sha: str, date: str, file: str) -> str:
    return f"{RAW}/{repo}/{sha}/{date}/{urllib.parse.quote(file)}"


def call(method: str, url: str, token: str, data: dict | None = None) -> dict:
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, method=method,
                                 headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            for header in ("X-App-Usage", "X-Business-Use-Case-Usage"):
                try:
                    raw = json.loads(resp.headers.get(header) or "{}")
                except ValueError:
                    continue
                for usage in ([raw] if header == "X-App-Usage" else [u for v in raw.values() for u in v]):
                    LAST_USAGE.update({k: v for k, v in usage.items() if k in ("call_count", "total_cputime", "total_time")})
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:400]
        raise PublishError(f"{method} {url.split('?')[0]} -> HTTP {exc.code}: {detail}") from None
    except urllib.error.URLError as exc:
        raise PublishError(f"{method} {url.split('?')[0]} -> {exc.reason}") from None


def wait_ready(container: str, token: str, sleep=time.sleep) -> None:
    sleep(FIRST_WAIT)
    for _ in range(POLL_TRIES):
        status = call("GET", f"{API}/{container}?fields=status_code", token).get("status_code")
        if status in ("FINISHED", "PUBLISHED"):
            return
        if status in ("ERROR", "EXPIRED"):
            raise PublishError(f"container {container} status {status}")
        sleep(POLL_SECONDS)
    raise PublishError(f"container {container} not ready after {POLL_TRIES * POLL_SECONDS}s")


def publish_post(post: dict, urls: list[str], user_id: str, token: str, sleep=time.sleep) -> str:
    """Create containers and publish. One slide -> single image post, 2+ -> carousel.

    Every post gets Instagram's "AI info" label (is_ai_generated, user request 2026-12-26).
    For a carousel the flag goes on the carousel container only, as the API requires.
    """
    media = f"{API}/{user_id}/media"
    alts = [img.get("alt", "") for img in post["images"]]
    if len(urls) == 1:
        container = call("POST", media, token, {"image_url": urls[0], "caption": post["caption"],
                                                "alt_text": alts[0], **AI_LABEL})["id"]
    else:
        children = [call("POST", media, token, {"image_url": u, "is_carousel_item": "true", "alt_text": a})["id"]
                    for u, a in zip(urls, alts)]
        for child in children:
            wait_ready(child, token, sleep)
        container = call("POST", media, token, {"media_type": "CAROUSEL", "children": ",".join(children),
                                                "caption": post["caption"], **AI_LABEL})["id"]
    wait_ready(container, token, sleep)
    return call("POST", f"{API}/{user_id}/media_publish", token, {"creation_id": container})["id"]


def run(manifest_path: Path, sha: str, dry_run: bool, now: datetime, poster=publish_post,
        count: int | None = None, min_gap: int | None = None, last_post=None, label_check=None) -> dict:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    state_path = manifest_path.with_name("posted.json")
    state = load_state(state_path)
    todo = pending(manifest, state)
    batch = todo[:count if count else how_many(len(todo), now)]
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    report = {"date": manifest["date"], "dry_run": dry_run, "pending": len(todo), "done": [], "errors": []}
    if batch and not dry_run and min_gap and (reason := gap_wait(now, min_gap, last_post or last_post_time)):
        report["waiting"] = reason
        return report
    for post in batch:
        urls = [image_url(repo, sha, manifest["date"], img["file"]) for img in post["images"]]
        if dry_run:
            report["done"].append({"id": post["id"], "title": post["title"], "slides": len(urls), "first": urls[0]})
            continue
        if usage_percent() >= USAGE_STOP:
            report["stopped"] = f"app call budget at {usage_percent()}%; the rest wait for the next run"
            break
        try:
            media_id = poster(post, urls, os.environ["IG_USER_ID"], os.environ["IG_ACCESS_TOKEN"])
        except (PublishError, KeyError) as exc:
            count_failure(state, post["id"], str(exc))
            report["errors"].append({"id": post["id"], "error": str(exc)[:400]})
            if is_rate_limit(str(exc)):
                report["stopped"] = "Meta call limit reached; the rest wait for the next run"
                break
            continue
        state.setdefault("posted", {})[post["id"]] = {"media_id": media_id, "at": now.astimezone(KST).isoformat()}
        report["done"].append({"id": post["id"], "title": post["title"], "media_id": media_id,
                               "ai_label": (label_check or ai_label_on)(media_id)})
    if not dry_run:
        state_path.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    return report


def ai_label_on(media_id: str) -> bool | None:
    """Read back whether Instagram kept the AI label on a published post (None if it cannot be read)."""
    try:
        data = call("GET", f"{API}/{media_id}?fields=is_ai_generated", os.environ["IG_ACCESS_TOKEN"])
    except (PublishError, KeyError):
        return None
    return data.get("is_ai_generated")


def last_post_time(user_id: str, token: str) -> datetime | None:
    """When the account last posted (any post, also ones made by hand in the app)."""
    data = call("GET", f"{API}/{user_id}/media?fields=timestamp&limit=1", token).get("data") or []
    if not data:
        return None
    return datetime.strptime(data[0]["timestamp"], "%Y-%m-%dT%H:%M:%S%z")


def gap_wait(now: datetime, min_gap: int, last_post=last_post_time) -> str | None:
    """A reason to wait when the latest post is younger than min_gap minutes, else None."""
    try:
        last = last_post(os.environ["IG_USER_ID"], os.environ["IG_ACCESS_TOKEN"])
    except (PublishError, KeyError, ValueError) as exc:
        return f"could not read the latest post time, so nothing is posted: {str(exc)[:200]}"
    if last is None:
        return None
    minutes = (now - last).total_seconds() / 60
    if minutes < min_gap:
        return f"latest post {minutes:.0f} min ago; the next one waits until {min_gap} min have passed"
    return None


def check_account(user_id: str, token: str) -> dict:
    """Read-only check that the token, host and account ID work: account name and today's quota."""
    info = call("GET", f"{API}/{user_id}?fields=username", token)
    limit = call("GET", f"{API}/{user_id}/content_publishing_limit?fields=quota_usage,config", token)
    data = (limit.get("data") or [{}])[0]
    return {"host": HOST, "username": info.get("username"), "quota_usage": data.get("quota_usage"),
            "quota_total": (data.get("config") or {}).get("quota_total")}


def refresh_token(out: Path, token: str) -> dict:
    """Extend the long-lived token (60 days from now). Writes the returned token to `out` for the
    workflow to store; reports only whether it changed and the days left, never the token."""
    query = urllib.parse.urlencode({"grant_type": "ig_refresh_token", "access_token": token})
    try:
        with urllib.request.urlopen(f"{REFRESH_URL}?{query}", timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise PublishError(f"token refresh -> HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')[:300]}") from None
    new = data["access_token"]
    out.write_text(new, encoding="utf-8")
    os.chmod(out, 0o600)
    return {"changed": new != token, "days_left": round(int(data.get("expires_in", 0)) / 86400, 1)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("manifest", nargs="?", help="[date]/manifest.json in the checked-out insta branch")
    parser.add_argument("--sha", help="commit of the insta branch (image URLs point at it)")
    parser.add_argument("--dry-run", action="store_true", help="show what would be posted, call nothing")
    parser.add_argument("--count", type=int, help="post up to N now (manual catch-up), ignoring the day's slots")
    parser.add_argument("--check", action="store_true", help="read-only token/account check, posts nothing")
    parser.add_argument("--min-gap", type=int, help="post nothing until this many minutes after the account's latest post")
    parser.add_argument("--pending", action="store_true", help="print how many posts of the manifest still wait, call nothing")
    parser.add_argument("--refresh-token-out", help="refresh IG_ACCESS_TOKEN and write the new one here")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if args.refresh_token_out:
        try:
            result = refresh_token(Path(args.refresh_token_out), os.environ["IG_ACCESS_TOKEN"])
        except (PublishError, KeyError) as exc:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
            return 1
        print(json.dumps({"ok": True, **result}, ensure_ascii=False))
        return 0
    if args.check:
        try:
            result = check_account(os.environ["IG_USER_ID"], os.environ["IG_ACCESS_TOKEN"])
        except (PublishError, KeyError) as exc:
            print(json.dumps({"ok": False, "host": HOST, "error": str(exc)}, ensure_ascii=False))
            return 1
        print(json.dumps({"ok": True, **result}, ensure_ascii=False))
        return 0
    if args.pending and args.manifest:
        manifest_path = Path(args.manifest)
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        print(len(pending(manifest, load_state(manifest_path.with_name("posted.json")))))
        return 0
    if not args.manifest or not args.sha:
        parser.error("manifest and --sha are required")
    report = run(Path(args.manifest), args.sha, args.dry_run, datetime.now(KST), count=args.count,
                 min_gap=args.min_gap)
    print(json.dumps(report, ensure_ascii=False, indent=1))
    hard = [e for e in report["errors"] if not is_rate_limit(e["error"])]
    return 1 if hard else 0


if __name__ == "__main__":
    sys.exit(main())
