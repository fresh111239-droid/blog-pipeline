import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from contact_sheet import GAP, build_sheet, image_paths, main  # noqa: E402


def _png(path: Path, size: tuple[int, int]) -> Path:
    Image.new("RGB", size, (10, 20, 30)).save(path)
    return path


def test_order_is_thumbnail_then_body_numbers(tmp_path):
    for name in ["body-10.png", "body-2.png", "thumbnail.png", "body-1.png"]:
        _png(tmp_path / name, (10, 10))
    assert [p.name for p in image_paths(tmp_path)] == ["thumbnail.png", "body-1.png", "body-2.png", "body-10.png"]


def test_sheet_is_two_columns_with_scaled_tiles(tmp_path):
    paths = [_png(tmp_path / "thumbnail.png", (1080, 1080)), _png(tmp_path / "body-1.png", (1080, 1350)),
             _png(tmp_path / "body-2.png", (1080, 1350))]
    sheet = build_sheet(paths, tile_width=540)
    assert sheet.width == 540 * 2 + GAP
    assert sheet.height == 675 + 675 + GAP  # row1 = tallest tile (body-1), row2 = body-2


def test_main_writes_jpeg_and_fails_without_pngs(tmp_path, capsys):
    assert main([str(tmp_path)]) == 1
    _png(tmp_path / "thumbnail.png", (100, 100))
    assert main([str(tmp_path)]) == 0
    assert (tmp_path / "_sheet.jpg").exists()
