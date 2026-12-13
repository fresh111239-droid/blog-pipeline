"""The save-econote-markdown workflow must accept every report heading the topic side sends.

The workflow checks the heading and the first six section titles before it stores a file in
daliymdfile/. A heading it does not know means the day's file is never saved and the 08:00
routine finds no input. This runs the workflow's own validation code (everything before the
GitHub calls) against sample reports.
"""
import base64
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "save-econote-markdown.yml"
DATE = "2026-12-13"
SECTIONS = ["최우선 글감", "국내경제", "해외경제", "암호화폐", "부동산", "대출 / 정책", "그게 좀 궁금해서"]


def validation_script() -> str:
    text = WORKFLOW.read_text(encoding="utf-8")
    script = re.search(r"python3 - <<'PY'\n(.*?)\n\s*PY\n", text, re.S).group(1)
    script = textwrap.dedent(script)
    return script.split("endpoint = f", 1)[0]  # the part before any network call


def check(heading: str, sections: list[str]) -> subprocess.CompletedProcess:
    body = "\n".join([heading, ""] + [f"## {s}\n\n내용\n" for s in sections])
    env = {**os.environ, "REPORT_DATE": DATE, "PREVIOUS_BLOB": "", "REPO_TOKEN": "x",
           "REPORT_BASE64": base64.b64encode(body.encode("utf-8")).decode()}
    return subprocess.run([sys.executable, "-c", validation_script()], env=env, capture_output=True, text=True)


def test_old_moneyindex_heading_still_accepted():
    assert check(f"# {DATE} | moneyindex 취재 데이터", SECTIONS[:6]).returncode == 0


def test_two_blog_brief_heading_is_accepted():
    result = check(f"# {DATE} | 머니인덱스·그게 좀 궁금해서 취재 브리프", SECTIONS)
    assert result.returncode == 0, result.stderr


def test_brief_heading_with_wrong_date_is_rejected():
    result = check("# 2026-12-12 | 머니인덱스·그게 좀 궁금해서 취재 브리프", SECTIONS)
    assert result.returncode != 0 and "heading" in result.stderr


def test_brief_with_sections_out_of_order_is_rejected():
    swapped = [SECTIONS[0], SECTIONS[2], SECTIONS[1]] + SECTIONS[3:]
    result = check(f"# {DATE} | 머니인덱스·그게 좀 궁금해서 취재 브리프", swapped)
    assert result.returncode != 0 and "sections" in result.stderr
