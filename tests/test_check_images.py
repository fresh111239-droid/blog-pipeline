import sys
from pathlib import Path

import pytest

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


def test_no_watermark_passes():
    # 2026-12-25 사용자 결정: 이미지에 워터마크를 넣지 않는다
    assert watermark_problems(None, [item(72, 1220, 700, 1278)]) == []


def test_watermark_element_or_text_fails():
    assert watermark_problems(wm(), [])
    assert watermark_problems(None, [item(72, 1220, 700, 1278, label="moneyindex")])


from check_images import expand_html_args, meta_problems, resolve_out  # noqa: E402


def test_glob_is_expanded_inside_the_script(tmp_path):
    src = tmp_path / "images" / "src"
    src.mkdir(parents=True)
    for name in ("thumbnail.html", "body-1.html", "body-2.html"):
        (src / name).write_text("<p>x</p>", encoding="utf-8")
    found = expand_html_args([str(src / "*.html")])
    assert sorted(p.name for p in found) == ["body-1.html", "body-2.html", "thumbnail.html"]
    assert expand_html_args([str(src / "body-1.html")]) == [src / "body-1.html"]


def test_out_defaults_to_images_folder_and_rejects_outside_paths(tmp_path):
    html = tmp_path / "post" / "images" / "src" / "body-1.html"
    html.parent.mkdir(parents=True)
    html.write_text("x", encoding="utf-8")
    images = tmp_path / "post" / "images"
    assert resolve_out([html], None) == images.resolve()
    assert resolve_out([html], images) == images.resolve()
    with pytest.raises(ValueError):
        resolve_out([html], tmp_path / "c" / "Users" / "images")  # Git Bash /c/Users 경로가 잘못 풀린 경우


def label(text):
    return {"label": text, "font": 30.0, "left": 100, "top": 100, "right": 300, "bottom": 140}


def test_body_image_needs_category_tag_and_no_source_line():
    ok = [label("AI · 승인과 사용량 점검"), label("본문")]
    assert meta_problems(ok, is_thumbnail=False) == []
    no_tag = meta_problems([label("본문")], False)
    assert any("카테고리 태그" in p for p in no_tag)
    with_source = meta_problems([label("부동산 · 서울"), label("출처 금융위원회")], False)
    assert any("출처 줄" in p for p in with_source)
    assert meta_problems([label("부동산 · 서울"), label("사진 연합뉴스")], False)
    assert meta_problems([label("제목만")], is_thumbnail=True) == []
    assert meta_problems([label("제목만"), label("출처 SEC")], is_thumbnail=True)


def test_new_and_old_stock_economy_tags_both_pass():
    assert meta_problems([label("해외경제 · 실적")], False) == []
    assert meta_problems([label("국내경제 · 공시")], False) == []
    # 옛 이름으로 만든 이미지(2026-12-09~11 글)도 다시 검사할 수 있어야 한다
    assert meta_problems([label("해외주식 · 실적")], False) == []


def test_glob_works_inside_a_folder_with_brackets(tmp_path):
    src = tmp_path / "[대출·정책] 글" / "images" / "src"
    src.mkdir(parents=True)
    (src / "body-1.html").write_text("x", encoding="utf-8")
    (src / "body-2.html").write_text("x", encoding="utf-8")
    found = expand_html_args([str(src / "*.html")])
    assert [p.name for p in found] == ["body-1.html", "body-2.html"]


def test_image_text_keeps_the_blog_tone():
    from check_images import tone_problems
    assert tone_problems([{**label("특정 기간이 지나면 저장한"), "text": "특정 기간이 지나면 저장한 작품은 만료됩니다"}])
    assert tone_problems([label("먼저 봅니다. 그다음 저장")]) and tone_problems([label("확인하세요!")])
    fine = ["기준이 아니다", "특징을 지니다", "신청 필요", "좋아요 수", "만료 전에는 횟수 제한 없이 시청"]
    assert tone_problems([label(t) for t in fine]) == []
    assert tone_problems([{"label": "막대", "font": None}]) == []


@pytest.mark.parametrize("text", ["다시 저장할 수 있어요", "이렇게 보여요", "새로 받으면 돼요", "먼저 확인하십시오"])
def test_other_polite_endings_are_caught(text):
    from check_images import tone_problems
    assert tone_problems([label(text)])
