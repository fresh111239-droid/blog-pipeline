"""블로그 작업 홈페이지(1단계: 자료 수집).

실행: python -m app.server  →  http://127.0.0.1:8000
내 PC(127.0.0.1)에서만 연다. 화면은 모은 자료를 보여 주고 수집을 시작하는 곳이다.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from urllib.parse import quote, urlparse

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app import config
from app.collect import STEP_LABELS, STEPS
from app.jobs import CollectQueue, available_dates, day_topics, input_path, progress, read_status, valid_date

log = logging.getLogger(__name__)
TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
FIRST_LINE_DATE = re.compile(r"^#\s*(\d{4}-\d{2}-\d{2})")
PREVIEW_CHARS = 700
ALLOWED_HOSTS = {f"{config.HOST}:{config.PORT}", f"localhost:{config.PORT}"}

app = FastAPI(title="블로그 작업 홈페이지", docs_url=None, redoc_url=None)
jobs = CollectQueue()


def _check_origin(request: Request) -> None:
    """다른 사이트가 이 PC의 홈페이지로 요청을 보내는 것을 막는다."""
    source = request.headers.get("origin") or request.headers.get("referer")
    if source and urlparse(source).netloc not in ALLOWED_HOSTS:
        raise HTTPException(403, "이 홈페이지 화면에서만 실행할 수 있습니다")


def _require_date(date: str) -> None:
    if not valid_date(date) or input_path(date) is None:
        raise HTTPException(404, f"{date} 입력 md가 없습니다")


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _file_url(path: Path) -> str:
    return "/files/" + path.resolve().relative_to(config.OUTPUT.resolve()).as_posix()


def _page_previews(folder: Path) -> list[dict]:
    previews = []
    for sub in ("pages", "docs"):
        for path in sorted((folder / "sources" / sub).glob("*.md")):
            text = path.read_text(encoding="utf-8")
            head, _, body = text.partition("\n---\n")
            previews.append({"name": f"{sub}/{path.name}", "url": _file_url(path),
                             "head": [line[2:] for line in head.splitlines() if line.startswith("- ")],
                             "body": body.strip()[:PREVIEW_CHARS]})
    return previews


@app.get("/", response_class=HTMLResponse)
def index(request: Request, error: str = "") -> HTMLResponse:
    today = config.now_kst().date().isoformat()
    return TEMPLATES.TemplateResponse(request, "index.html", {
        "dates": available_dates(), "today": today, "error": error,
    })


@app.post("/upload")
async def upload(request: Request, file: UploadFile = File(...)) -> RedirectResponse:
    _check_origin(request)
    data = await file.read(config.MAX_UPLOAD_BYTES + 1)
    problem = ""
    if not (file.filename or "").lower().endswith(".md"):
        problem = "md 파일만 올릴 수 있습니다"
    elif len(data) > config.MAX_UPLOAD_BYTES:
        problem = "파일이 1MB보다 큽니다"
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text, problem = "", problem or "UTF-8 글자로 읽을 수 없는 파일입니다"
    match = FIRST_LINE_DATE.match(text.lstrip())
    if not problem and not match:
        problem = "첫 줄에 '# YYYY-MM-DD | ...' 날짜가 없습니다"
    if problem:
        return RedirectResponse(f"/?error={quote(problem)}", status_code=303)
    date = match.group(1)
    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    (config.UPLOAD_DIR / f"{date}.md").write_text(text, encoding="utf-8")
    log.info("uploaded input for %s", date)
    return RedirectResponse(f"/day/{date}", status_code=303)


@app.get("/day/{date}", response_class=HTMLResponse)
def day(request: Request, date: str) -> HTMLResponse:
    _require_date(date)
    rows = []
    for item in day_topics(date):
        status = read_status(item.folder)
        done, total = progress(status)
        rows.append({"item": item, "status": status, "done": done, "total": total,
                     "pending": jobs.is_pending(date, item.index)})
    busy = any(r["pending"] or r["status"].get("state") in ("queued", "running") for r in rows)
    return TEMPLATES.TemplateResponse(request, "day.html", {
        "date": date, "rows": rows, "busy": busy, "source": input_path(date).relative_to(config.ROOT).as_posix(),
    })


@app.post("/day/{date}/collect")
def collect(request: Request, date: str, index: str = Form("all")) -> RedirectResponse:
    _check_origin(request)
    _require_date(date)
    indexes = [t.index for t in day_topics(date)] if index == "all" else [int(index)] if index.isdigit() else []
    for i in indexes:
        jobs.submit(date, i)
    return RedirectResponse(f"/day/{date}", status_code=303)


@app.get("/day/{date}/topic/{index}", response_class=HTMLResponse)
def topic(request: Request, date: str, index: int) -> HTMLResponse:
    _require_date(date)
    item = next((t for t in day_topics(date) if t.index == index), None)
    if item is None:
        raise HTTPException(404, "글감이 없습니다")
    sources = item.folder / "sources"
    status = read_status(item.folder)
    photos = sorted((sources / "photos").glob("*.jpg")) if (sources / "photos").exists() else []
    return TEMPLATES.TemplateResponse(request, "topic.html", {
        "date": date, "item": item, "status": status, "steps": STEPS, "labels": STEP_LABELS,
        "busy": jobs.is_pending(date, index) or status.get("state") in ("queued", "running"),
        "keywords": _read_json(sources / "keywords.json"),
        "brief": _read_json(sources / "ai_brief.json").get("queries", {}),
        "pages": _page_previews(item.folder),
        "photos": [_file_url(p) for p in photos],
        "folder": item.folder.relative_to(config.ROOT).as_posix(),
    })


@app.get("/files/{path:path}")
def files(path: str) -> FileResponse:
    """output/ 안의 파일만 보여 준다."""
    root = config.OUTPUT.resolve()
    target = (root / path).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise HTTPException(404, "파일이 없습니다")
    media = "text/plain; charset=utf-8" if target.suffix in (".md", ".json") else None
    return FileResponse(target, media_type=media)


def main() -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    uvicorn.run(app, host=config.HOST, port=config.PORT)


if __name__ == "__main__":
    main()
