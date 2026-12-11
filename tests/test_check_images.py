import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from check_images import (  # noqa: E402
    BODY_HEIGHT, MARGIN, THUMB_HEIGHT, frame_height, layout_problems, safe_box,
    watermark_problems)


def item(left, top, right, bottom, font=32.0, label="t"):
    return {"label": label, "font": font, "left": left, "top": top, "right": right, "bottom": bottom}


BODY = safe_box(BODY_HEIGHT)


def test_frame_height_by_name():
    assert frame_height(Path("thumbnail.html")) == THUMB_HEIGHT
    assert frame_height(Path("body-1.html")) == BODY_HEIGHT


def test_inside_margin_and_big_enough_passes():
    assert layout_problems([item(MARGIN, MARGIN, 1008, 1278), item(100, 500, 900, 560)], BODY) == []


def test_text_in_margin_fails():
    assert layout_problems([item(40, 500, 400, 540)], BODY)
    assert layout_problems([item(100, 1290, 400, 1330, label="출처")], BODY)


def test_small_text_fails_but_shapes_have_no_font():
    problems = layout_problems([item(100, 500, 400, 530, font=22)], BODY)
    assert any("22px" in p for p in problems)
    assert layout_problems([item(100, 500, 400, 530, font=None)], BODY) == []


def test_subpixel_tolerance():
    assert layout_problems([item(MARGIN - 0.5, MARGIN - 0.5, 1008.5, 1278.5)], BODY) == []


def wm(left=850.0, top=1220.0, right=1008.0, bottom=1278.0, text="moneyindex", font=30.0):
    return {"text": text, "font": font, "left": left, "top": top, "right": right, "bottom": bottom}


def test_watermark_in_bottom_right_passes():
    assert watermark_problems(wm(), [item(72, 1220, 700, 1278)], BODY_HEIGHT) == []


def test_watermark_missing_or_wrong_text_fails():
    assert watermark_problems(None, [], BODY_HEIGHT)
    assert watermark_problems(wm(text="블로그"), [], BODY_HEIGHT)


def test_watermark_must_sit_bottom_right():
    assert watermark_problems(wm(left=72, right=230), [], BODY_HEIGHT)
    assert watermark_problems(wm(top=300, bottom=358), [], BODY_HEIGHT)


def test_watermark_overlapping_text_fails():
    problems = watermark_problems(wm(), [item(72, 1220, 900, 1278, label="출처")], BODY_HEIGHT)
    assert any("출처" in p for p in problems)


def test_watermark_thumbnail_height():
    assert watermark_problems(wm(top=950, bottom=1008), [], THUMB_HEIGHT) == []
