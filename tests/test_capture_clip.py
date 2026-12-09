import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from capture_clip import SAFE, outside_safe  # noqa: E402


def box(left, top, right, bottom, label="t"):
    return {"label": label, "left": left, "top": top, "right": right, "bottom": bottom}


def test_inside_safe_zone_passes():
    assert outside_safe([box(64, 270, 1016, 1248), box(100, 500, 900, 600)]) == []


def test_text_in_bottom_ui_area_fails():
    problems = outside_safe([box(100, 1300, 500, 1350, "출처")])
    assert len(problems) == 1 and "출처" in problems[0]


def test_text_in_top_ui_area_or_sides_fails():
    assert outside_safe([box(100, 200, 500, 260)])
    assert outside_safe([box(40, 500, 500, 560)])
    assert outside_safe([box(100, 500, 1040, 560)])


def test_subpixel_tolerance():
    assert outside_safe([box(SAFE.left - 0.5, SAFE.top - 0.5, SAFE.right + 0.5, SAFE.bottom + 0.5)]) == []
