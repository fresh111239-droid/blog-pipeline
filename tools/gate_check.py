"""관문 R·F의 기계적으로 셀 수 있는 항목을 파일을 열지 않고 재는 도구.

오케스트레이터가 research.md(2~7만 자)와 factcheck.md(최대 2.7만 자)를 통째로 읽지 않고
짧은 JSON만 보게 해 토큰을 아낀다. 의미 판단(출처가 1차인지, 문맥이 맞는지)은 하지 않는다.

    python tools/gate_check.py research "output/.../research.md" [--category "대출 / 정책"]
    python tools/gate_check.py factcheck "output/.../factcheck.md"

종료 코드: ok면 0, 아니면 1.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

MIN_SOURCES = 8
MIN_KINDS = 3
MAX_DOMAIN_SHARE = 0.5
POLICY_CATEGORIES = ("대출", "정책")
RESEARCH_SIZE_LIMIT = 30_000  # researcher.md "크기 상한"과 같은 값

SOURCE_LINE = re.compile(r"^\s*\d+\.\s*\[(?P<grade>[ABC])\s*[·・.]\s*(?P<kind>[^\]]+)\](?P<rest>.*)$")
URL = re.compile(r"https?://[^\s)>\]]+")
# 한글·라틴·한자·숫자·기호 밖의 문자(키릴·태국·아랍·가나 등)는 깨진 글자 신호다.
STRAY_SCRIPTS = re.compile(
    "[Ѐ-ӿ฀-๿؀-ۿ֐-׿ऀ-ॿ぀-ヿ]"
)


def _section(text: str, title: str) -> str:
    """'## title'로 시작하는 절의 본문을 돌려준다. 없으면 빈 문자열."""
    match = re.search(rf"^##\s*(?:\d+\.\s*)?{re.escape(title)}[^\n]*\n(.*?)(?=^##\s|\Z)", text, re.S | re.M)
    return match.group(1) if match else ""


def parse_sources(text: str) -> list[dict]:
    block = _section(text, "참고 소스")
    sources = []
    for line in block.splitlines():
        m = SOURCE_LINE.match(line)
        if not m:
            continue
        url = URL.search(m.group("rest"))
        domain = urlparse(url.group(0)).netloc.lower().removeprefix("www.") if url else ""
        sources.append(
            {
                "grade": m.group("grade"),
                "kind": m.group("kind").strip(),
                "domain": domain,
                "opened": "미열람" not in line,
            }
        )
    return sources


def _site(domain: str) -> str:
    """같은 기관의 하위 도메인을 한 곳으로 센다(www.korea.kr / m.korea.kr)."""
    parts = domain.split(".")
    if len(parts) >= 3 and parts[-2] in {"co", "go", "or", "ne", "ac"}:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:]) if len(parts) >= 2 else domain


def check_research(text: str, category: str = "") -> dict:
    sources = parse_sources(text)
    opened = [s for s in sources if s["opened"]]
    kinds = {s["kind"].split("·")[0].strip() for s in opened} | {s["grade"] for s in opened}
    sites = Counter(_site(s["domain"]) for s in opened if s["domain"])
    top_site, top_count = (sites.most_common(1)[0] if sites else ("", 0))
    share = top_count / len(opened) if opened else 0.0
    problems: list[str] = []

    if len(opened) < MIN_SOURCES:
        problems.append(f"원문을 연 소스 {len(opened)}개 (최소 {MIN_SOURCES}개)")
    grade_kinds = {s["grade"] for s in opened}
    if len(grade_kinds) < 2 and len(kinds) < MIN_KINDS:
        problems.append(f"소스 성격 {len(kinds)}종류 (최소 {MIN_KINDS}종류)")
    if opened and share > MAX_DOMAIN_SHARE:
        problems.append(f"한 도메인({top_site}) 비중 {share:.0%} (절반 이하여야 함)")
    if not _section(text, "용어 정의"):
        problems.append('"용어 정의" 섹션 없음')
    if "비판" not in text and "반론" not in text:
        problems.append("비판·반론 출처나 검색 기록 없음")
    if any(word in category for word in POLICY_CATEGORIES) and not _section(text, "독자 질문"):
        problems.append('대출 / 정책인데 "독자 질문" 섹션 없음')
    stray = sorted(set(STRAY_SCRIPTS.findall(text)))
    if stray:
        problems.append("깨진 글자 의심: " + "".join(stray[:10]))
    warnings: list[str] = []
    if len(text) > RESEARCH_SIZE_LIMIT:
        # 막지 않는다. 다시 돌리는 비용이 긴 파일보다 크다. 다음 실행의 길이 지침용 기록이다.
        warnings.append(f"research.md {len(text):,}자 (권장 {RESEARCH_SIZE_LIMIT:,}자 이하)")

    needs = [line.strip() for line in text.splitlines() if "[렌더링 필요]" in line or "[문서 필요]" in line]
    return {
        "ok": not problems,
        "problems": problems,
        "warnings": warnings,
        "opened_sources": len(opened),
        "kinds": sorted(kinds),
        "grades": dict(Counter(s["grade"] for s in opened)),
        "top_site": {"name": top_site, "share": round(share, 2)},
        "chars": len(text),
        "needs_fetch": needs,
        "note": "기계 항목만 쟀다. 공식 1차 출처 여부·수치 대조는 핵심 사실 검증표 줄만 따로 본다.",
    }


VERDICT = re.compile(r"\b(PASS|FAIL)\b")


def _heading_verdicts(text: str) -> list[str]:
    """제목 줄(#)마다 첫 PASS/FAIL 하나씩. 'PASS (1차 FAIL → …)'는 PASS로 센다."""
    found = []
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            m = VERDICT.search(line)
            if m:
                found.append(m.group(1))
    return found


def check_factcheck(text: str) -> dict:
    problems: list[str] = []
    head, _, image_part = text.partition("이미지 검수")
    text_verdicts = _heading_verdicts(head)
    text_verdict = text_verdicts[-1] if text_verdicts else None
    image_verdicts = _heading_verdicts("#" + image_part) if image_part else []
    image_verdict = image_verdicts[-1] if image_verdicts else None

    if text_verdict != "PASS":
        problems.append(f"글 검수 판정이 PASS가 아님 ({text_verdict})")
    if "이미지에 쓸 수 있는 사실" not in text:
        problems.append('"이미지에 쓸 수 있는 사실" 섹션 없음')
    pending = [ln.strip() for ln in text.splitlines() if re.search(r"사람이 확인|확인 필요", ln)]
    # "사람이 확인할 것: 없음" 같은 빈 항목은 미결이 아니다.
    pending = [ln for ln in pending if not re.search(r"(없음|없다|해당 없음)\W*$", ln)]
    if pending:
        problems.append(f"미결 항목 {len(pending)}줄: {pending[0][:60]}")
    if image_part and image_verdict != "PASS":
        problems.append(f"이미지 검수 판정이 PASS가 아님 ({image_verdict})")
    return {
        "ok": not problems,
        "problems": problems,
        "text_verdict": text_verdict,
        "image_verdict": image_verdict,
        "chars": len(text),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("kind", choices=["research", "factcheck"])
    parser.add_argument("path")
    parser.add_argument("--category", default="")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    path = Path(args.path)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        print(json.dumps({"ok": False, "problems": [f"파일을 읽지 못함: {exc}"]}, ensure_ascii=False))
        return 1
    result = check_research(text, args.category) if args.kind == "research" else check_factcheck(text)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
