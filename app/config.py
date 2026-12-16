"""경로와 숫자 설정을 한곳에 둔다."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
OUTPUT = ROOT / "output"
INPUT_DIR = ROOT / "daliymdfile"
UPLOAD_DIR = OUTPUT / "_uploads"          # 화면에서 올린 md. output/은 .gitignore에 있다
USER_IMAGES = ROOT / "user-images"
POSTS_SUBDIR = "최우선 글감"               # daily-routine.md 산출물 폴더 구조

HOST = "127.0.0.1"                         # 내 PC에서만 연다
PORT = 8000
MAX_UPLOAD_BYTES = 1_000_000

MAX_LINKS = 4              # 글감 하나에서 열어 볼 공식 원문 수
MAX_PHOTOS = 2             # 대표 사진을 받아 볼 원문 수
PAGE_MAX_CHARS = 20_000    # 페이지 하나에서 저장할 글자 수
DOC_SUFFIXES = (".pdf", ".hwp", ".hwpx", ".docx", ".doc")

TIMEOUT_PER_PAGE = 60
TIMEOUT_NAVER = 180
TIMEOUT_SHORT = 90

KST = timezone(timedelta(hours=9))


def now_kst() -> datetime:
    return datetime.now(KST)


def post_dir(date: str, folder: str) -> Path:
    return OUTPUT / date / POSTS_SUBDIR / folder
