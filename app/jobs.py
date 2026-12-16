"""날짜별 글감 목록과 수집 작업 줄.

작업은 한 줄로 하나씩 돈다(네이버 조회 간격을 지키고 PC를 과하게 쓰지 않기 위해).
진행 상태는 `[글 폴더]/sources/status.json`에 쓰므로 홈페이지를 다시 켜도 남는다.
"""
from __future__ import annotations

import json
import logging
import queue
import re
import threading
from dataclasses import dataclass
from pathlib import Path

from app import config
from app.collect import STEPS, StepResult, collect_topic
from app.input_parser import Topic, folder_name, match_thumbnail, parse_input

log = logging.getLogger(__name__)
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass(frozen=True)
class DayTopic:
    index: int
    topic: Topic
    folder: Path
    short_name: str
    thumbnail: str | None


def valid_date(date: str) -> bool:
    return bool(DATE_RE.match(date))


def input_path(date: str) -> Path | None:
    """화면에서 올린 md가 있으면 그것, 없으면 daliymdfile/의 md."""
    for path in (config.UPLOAD_DIR / f"{date}.md", config.INPUT_DIR / f"{date}.md"):
        if path.exists():
            return path
    return None


def available_dates() -> list[str]:
    names = {p.stem for d in (config.INPUT_DIR, config.UPLOAD_DIR) if d.exists() for p in d.glob("*.md")}
    return sorted((n for n in names if valid_date(n)), reverse=True)


def day_topics(date: str) -> list[DayTopic]:
    path = input_path(date)
    if path is None:
        return []
    parsed = parse_input(path.read_text(encoding="utf-8"), date)
    thumbs = [p.name for p in config.USER_IMAGES.glob("*.png")] if config.USER_IMAGES.exists() else []
    items = []
    for i, topic in enumerate(parsed.topics):
        thumb = match_thumbnail(topic.title, date, thumbs)
        name = folder_name(topic.category, topic.title, thumb)
        items.append(DayTopic(i, topic, config.post_dir(date, name), name.split("] ", 1)[-1], thumb))
    return items


def read_status(folder: Path) -> dict:
    try:
        return json.loads((folder / "sources" / "status.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_status(folder: Path, status: dict) -> None:
    path = folder / "sources" / "status.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(status, ensure_ascii=False, indent=1), encoding="utf-8")


def _step_dict(result: StepResult) -> dict:
    return {"ok": result.ok, "summary": result.summary}


class CollectQueue:
    def __init__(self) -> None:
        self._queue: queue.Queue[tuple[str, int]] = queue.Queue()
        self._pending: set[tuple[str, int]] = set()
        self._lock = threading.Lock()
        self._worker = threading.Thread(target=self._run, name="collect-worker", daemon=True)
        self._worker.start()

    def submit(self, date: str, index: int) -> bool:
        """줄에 넣는다. 이미 기다리거나 도는 중이면 False."""
        items = {t.index: t for t in day_topics(date)}
        if index not in items:
            return False
        with self._lock:
            if (date, index) in self._pending:
                return False
            self._pending.add((date, index))
        item = items[index]
        _write_status(item.folder, {"state": "queued", "title": item.topic.title,
                                    "queued": config.now_kst().isoformat(timespec="seconds"), "steps": {}})
        self._queue.put((date, index))
        return True

    def is_pending(self, date: str, index: int) -> bool:
        with self._lock:
            return (date, index) in self._pending

    def _run(self) -> None:
        while True:
            date, index = self._queue.get()
            try:
                self._collect(date, index)
            except Exception:  # noqa: BLE001 - 작업 하나의 실패가 줄 전체를 멈추지 않게 한다
                log.exception("collect failed for %s #%s", date, index)
            finally:
                with self._lock:
                    self._pending.discard((date, index))
                self._queue.task_done()

    def _collect(self, date: str, index: int) -> None:
        item = next((t for t in day_topics(date) if t.index == index), None)
        if item is None:
            return
        status = {"state": "running", "title": item.topic.title,
                  "started": config.now_kst().isoformat(timespec="seconds"), "steps": {}}
        _write_status(item.folder, status)

        def on_step(name: str, result: StepResult) -> None:
            nonlocal status
            status = {**status, "steps": {**status["steps"], name: _step_dict(result)}}
            _write_status(item.folder, status)

        try:
            collect_topic(item.topic, item.folder, item.short_name, on_step=on_step)
            final = {"state": "done"}
        except Exception as exc:  # noqa: BLE001
            log.exception("collect crashed for %s", item.folder)
            final = {"state": "error", "error": str(exc)}
        _write_status(item.folder, {**status, **final,
                                    "finished": config.now_kst().isoformat(timespec="seconds")})


def progress(status: dict) -> tuple[int, int]:
    return len(status.get("steps", {})), len(STEPS)
