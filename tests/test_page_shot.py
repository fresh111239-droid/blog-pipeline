import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from page_shot import COLUMNS, GAP, SLICE, WIDTH, lay_out, shoot, slices  # noqa: E402
from PIL import Image  # noqa: E402


def test_slices_cover_the_page_once():
    assert slices(SLICE * 2 + 10) == [(0, SLICE), (SLICE, SLICE), (SLICE * 2, 10)]
    assert slices(300) == [(0, 300)]


def test_columns_fill_a_sheet_before_a_new_one_starts():
    parts = [Image.new("RGB", (WIDTH, SLICE))] * COLUMNS + [Image.new("RGB", (WIDTH, 200))]
    sheets = lay_out(parts)
    assert [s.size for s in sheets] == [(WIDTH * COLUMNS + GAP * (COLUMNS - 1), SLICE), (WIDTH, 200)]


def test_missing_upload_files_are_an_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        shoot(tmp_path)
