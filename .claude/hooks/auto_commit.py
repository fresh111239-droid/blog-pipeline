"""PostToolUse hook: commit and push a rule file right after Claude edits it.

Skips files outside the repo, git-ignored files (output/, data/), and cloud
sessions (CLAUDE_CODE_REMOTE), so the daily cloud run never pushes.
Never blocks the tool call: always exits 0 and only logs to stderr.
"""
import json
import os
import subprocess
import sys

TIMEOUT_SEC = 30


def run_git(repo: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", repo, *args],
        capture_output=True, text=True, encoding="utf-8", timeout=TIMEOUT_SEC,
    )


def main() -> None:
    if os.environ.get("CLAUDE_CODE_REMOTE"):
        return
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
        return
    file_path = (payload.get("tool_input") or {}).get("file_path")
    repo = os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd")
    if not file_path or not repo:
        return

    repo = os.path.realpath(repo)
    target = os.path.realpath(file_path)
    if os.path.commonpath([repo, target]) != repo or not os.path.exists(target):
        return
    if run_git(repo, "check-ignore", "-q", target).returncode == 0:
        return

    rel = os.path.relpath(target, repo).replace(os.sep, "/")
    run_git(repo, "add", "--", rel)
    if run_git(repo, "diff", "--cached", "--quiet").returncode == 0:
        return

    commit = run_git(repo, "commit", "-q", "-m", f"chore: update {rel}")
    if commit.returncode != 0:
        print(f"auto-commit failed: {commit.stderr.strip()}", file=sys.stderr)
        return
    push = run_git(repo, "push", "-q")
    if push.returncode != 0:
        print(f"auto-push failed: {push.stderr.strip()}", file=sys.stderr)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # never block the edit
        print(f"auto-commit hook error: {exc}", file=sys.stderr)
    sys.exit(0)
