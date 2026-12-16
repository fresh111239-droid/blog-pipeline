"""tools/*.py를 별도 프로세스로 실행한다. 테스트에서는 같은 모양의 가짜로 바꿔 끼운다."""
from __future__ import annotations

import logging
import os
import subprocess
import sys
from dataclasses import dataclass
from typing import Protocol

from app.config import ROOT, TOOLS

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ToolOutput:
    code: int
    stdout: str
    stderr: str


class Runner(Protocol):
    def __call__(self, tool: str, args: list[str], timeout: int) -> ToolOutput: ...


def run_tool(tool: str, args: list[str], timeout: int) -> ToolOutput:
    """`python tools/<tool>.py args...`를 저장소 루트에서 실행한다. 시간 초과·실행 실패도 결과로 돌려준다."""
    command = [sys.executable, str(TOOLS / f"{tool}.py"), *args]
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    try:
        done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=timeout, env=env, check=False)
    except subprocess.TimeoutExpired:
        log.warning("%s timed out after %ss", tool, timeout)
        return ToolOutput(124, "", f"{timeout}초 안에 끝나지 않았다")
    except OSError as exc:
        log.exception("%s could not start", tool)
        return ToolOutput(127, "", f"실행하지 못했다: {exc}")
    if done.returncode:
        log.info("%s exited %s: %s", tool, done.returncode, done.stderr[-500:])
    return ToolOutput(done.returncode, done.stdout, done.stderr)
