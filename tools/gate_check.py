"""관문 R·F의 기계적으로 셀 수 있는 항목을 파일을 열지 않고 재는 도구.

오케스트레이터가 research.md(2~7만 자)와 factcheck.md(최대 2.7만 자)를 통째로 읽지 않고
짧은 JSON만 보게 해 토큰을 아낀다. 의미 판단(출처가 1차인지, 문맥이 맞는지)은 하지 않는다.

    python tools/gate_check.py research "output/.../research.md" [--category "대출 / 정책"]
    python tools/gate_check.py factcheck "output/.../factcheck.md"
    python tools/gate_check.py photos "output/[주제]"
    python tools/gate_check.py reader "output/[주제]" [--part page] [--was "고치기 전 사본 폴더"]

종료 코드: ok면 0, 아니면 1.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse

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
    image_part = re.split(r"^#+\s*티스토리 검수", image_part, flags=re.M)[0]  # 뒤에 붙는 다른 검수의 판정은 세지 않는다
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


PHOTOS_MIN = 2  # image-guide 7장 C 5번: 사진형 2~4장
PHOTO_TRIES_MIN = 4  # 이만큼 찾아봤으면 사진 없이 진행한다
PHOTO_CAPTION = re.compile(r"^\s*\*사진\s*[:：]", re.M)
PHOTO_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}


TRACKING = re.compile(r"^(?:utm_\w+|utm|fbclid|gclid)$")


def _page_key(url: str) -> str:
    """같은 기사를 가리키는 주소를 하나로 본다(#위치, 끝 빗금, 추적용 값은 버리고 기사 번호는 남긴다)."""
    parts = urlparse(url)
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query) if not TRACKING.match(k)])
    return f"{parts.netloc.lower().removeprefix('www.')}{parts.path.rstrip('/')}?{query}"


def _tried_pages(images: Path) -> set[str]:
    """사진을 찾아본 게시 페이지 주소. 받은 것(ext-sources.md 3번째 칸)과 못 받은 것(photo-tries.md)을 합친다."""
    pages: set[str] = set()
    for name, column in (("ext-sources.md", 2), ("ext/ext-sources.md", 2), ("photo-tries.md", 0)):
        path = images / name
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) > column and (m := URL.search(cells[column])):
                pages.add(_page_key(m.group(0)))
    return pages


def check_photos(folder: Path) -> dict:
    """본문 사진이 있는지, 없으면 찾아보기는 했는지. 마커가 남은 draft는 받아 둔 파일로 센다."""
    try:
        draft = (folder / "draft.md").read_text(encoding="utf-8")
    except OSError as exc:
        return {"ok": False, "problems": [f"draft.md를 읽지 못함: {exc}"], "photos": 0, "tries": 0}
    ext = folder / "images" / "ext"
    received = sum(p.suffix.lower() in PHOTO_SUFFIXES for p in ext.iterdir()) if ext.is_dir() else 0
    photos = received if "[IMAGE :" in draft else len(PHOTO_CAPTION.findall(draft))
    tries = len(_tried_pages(folder / "images"))
    ok = photos >= PHOTOS_MIN or tries >= PHOTO_TRIES_MIN
    problems = [] if ok else [
        f"본문 사진 {photos}장 (기준 {PHOTOS_MIN}장 이상). 찾아본 페이지 {tries}곳 (사진이 없으면 {PHOTO_TRIES_MIN}곳 이상 찾아본 뒤 넘어간다)"]
    return {"ok": ok, "problems": problems, "photos": photos, "tries": tries}


READER_PARTS = {"text": "글 읽기", "page": "화면 확인"}
READER_VERDICT = re.compile(r"[:：]\s*(PASS|FIX)\b")
READER_ITEM = re.compile(r'^\s*\d+\.\s*\[(글|질문|이미지|링크)\]\s*["“](.+?)["”]\s*\|')
NUMBERED = re.compile(r"^\s*\d+\.\s")


def _bare(text: str) -> str:
    """굵게·강조 표시와 띄어쓰기를 뺀 글. 옮겨 적은 말이 본문에 남아 있는지 찾을 때 쓴다."""
    return re.sub(r"\*\*|==|[\s\"“”'‘’]", "", text)


def _article(folder: Path, part: str) -> str:
    names = ("draft.md",) if part == "text" else ("draft.md", "tistory.md")
    return "\n".join((folder / n).read_text(encoding="utf-8") for n in names if (folder / n).is_file())


def _image_changed(name: str, now: Path, was: Path, part: str) -> bool:
    """그림을 다시 만들었거나, 글에서 쓰인 횟수가 줄었다."""
    new, old = now / "images" / name, was / "images" / name
    if _article(now, part).count(name) < _article(was, part).count(name):
        return True
    return new.is_file() and old.is_file() and new.read_bytes() != old.read_bytes()


def _reader_problems(fixes: list[tuple[str, str]], folder: Path, part: str, was: Path | None) -> list[str]:
    """고치기 전(was 없음)에는 가리킨 곳이 글에 있는지, 고친 뒤에는 그곳이 바뀌었는지 본다."""
    article, problems = _bare(_article(folder, part)), []
    for kind, quote in fixes:
        if kind == "질문":
            continue
        found = _bare(Path(quote).name if kind == "이미지" else quote) in article
        if was is None:
            problems += [] if found else [f"글에 없는 말을 가리켰다: {quote[:40]}"]
        elif found and not (kind == "이미지" and _image_changed(Path(quote).name, folder, was, part)):
            problems.append(f"아직 그대로다: {quote[:40]}")
    return problems


def check_reader(folder: Path, part: str = "text", was: Path | None = None) -> dict:
    """독자 검사(reader.md). was(고치기 전 사본)가 없으면 메모를 쓸 수 있는지, 있으면 적힌 곳이 고쳐졌는지 잰다.

    지적이 맞는지는 판단하지 않는다.
    """
    title = READER_PARTS[part]
    try:
        text = (folder / "reader.md").read_text(encoding="utf-8")
    except OSError as exc:
        return {"ok": False, "problems": [f"파일을 읽지 못함: {exc}"], "verdict": None, "items": 0, "open": 0,
                "questions": [], "links": []}
    head = re.search(rf"^##\s*{title}(.*)$", text, re.M)
    verdict = READER_VERDICT.search(head.group(1)) if head else None
    lines = [line for line in _section(text, title).splitlines() if NUMBERED.match(line)]
    items = [m.groups() for line in lines if (m := READER_ITEM.match(line))]
    fixes = [(kind, quote) for kind, quote in items if kind != "링크"]
    problems = []
    if not verdict:
        problems.append(f'"## {title}: PASS" 또는 "FIX" 줄이 없음')
    elif (verdict.group(1) == "FIX") != bool(fixes):
        problems.append(f"판정 {verdict.group(1)}인데 고칠 것이 {len(fixes)}개")
    if len(items) != len(lines):
        problems.append(f'모양이 다른 줄 {len(lines) - len(items)}개 (번호. [글] "옮긴 말" | 이유 | 방법)')
    places = _reader_problems(fixes, folder, part, was)
    return {"ok": not problems + places, "problems": problems + places, "verdict": verdict.group(1) if verdict else None,
            "items": len(fixes), "open": len(places) if was else None,
            "questions": [q for k, q in items if k == "질문"], "links": [q for k, q in items if k == "링크"]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("kind", choices=["research", "factcheck", "photos", "reader"])
    parser.add_argument("path")
    parser.add_argument("--category", default="")
    parser.add_argument("--part", choices=list(READER_PARTS), default="text", help="reader만: text(글 읽기), page(화면 확인)")
    parser.add_argument("--was", type=Path, help="reader만: 고치기 전 글 폴더 사본. 주면 적힌 곳이 고쳐졌는지 잰다")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    path = Path(args.path)
    if args.kind in ("photos", "reader"):
        result = check_photos(path) if args.kind == "photos" else check_reader(path, args.part, args.was)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["ok"] else 1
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
