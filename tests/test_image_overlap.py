import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from image_overlap import overlap_problems, photo_problems  # noqa: E402


def text(left, top, right, bottom, label="글자", owner=None):
    return {"label": label, "left": left, "top": top, "right": right, "bottom": bottom, "box": owner}


def box(left, top, right, bottom):
    return {"left": left, "top": top, "right": right, "bottom": bottom}


def found(texts=(), lines=(), boxes=()):
    return overlap_problems({"texts": list(texts), "lines": list(lines), "boxes": list(boxes)})


def test_clean_chart_passes():
    assert found([text(100, 400, 300, 440), text(100, 560, 300, 600)], [box(80, 400, 83, 700)],
                 [box(100, 450, 900, 540)]) == []


def test_axis_line_touching_a_label_is_caught():
    # the 2027-01-02 licence card: labels start on the chart's own border
    assert any("선" in p and "새 기준만" in p for p in found([text(93, 420, 265, 455, "새 기준만 적용")], [box(92, 400, 95, 780)]))
    assert found([text(100, 400, 300, 440)], [box(90, 436, 500, 438)])  # a horizontal rule under the text


def test_line_over_a_bar_is_caught_but_a_dot_or_a_short_touch_is_not():
    bar = box(270, 467, 986, 554)
    assert any("막대" in p for p in found(lines=[box(984, 400, 987, 780)], boxes=[bar]))
    assert found(lines=[box(266, 400, 269, 780)], boxes=[bar]) == []  # baseline just outside the bar
    assert found(lines=[box(100, 400, 103, 780)], boxes=[box(80, 500, 124, 544)]) == []  # timeline dot


def test_text_over_text_is_caught_but_stacked_lines_are_not():
    assert found([text(100, 400, 300, 440, "가"), text(250, 410, 500, 450, "나")])
    assert found([text(100, 400, 300, 440, "가"), text(100, 436, 300, 476, "나")]) == []


def test_text_half_on_a_bar_or_out_of_its_card_is_caught():
    bar = box(100, 400, 250, 460)
    assert found([text(120, 410, 300, 450)], boxes=[bar])
    assert found([text(120, 410, 240, 450)], boxes=[bar]) == []
    card = box(100, 400, 500, 460)
    assert any("밖" in p for p in found([text(120, 430, 480, 480, owner=card)], boxes=[card]))


HEAD = ('<!doctype html><meta charset="utf-8"><style>body{margin:0;width:1080px;height:1350px;position:relative;'
        'font:30px sans-serif}.a{position:absolute}</style>')


@pytest.fixture(scope="module")
def browser():
    sync_api = pytest.importorskip("playwright.sync_api")
    from check_images import launch
    with sync_api.sync_playwright() as p:
        opened = launch(p)
        yield opened
        opened.close()


@pytest.fixture(scope="module")
def measure(browser):
    from image_overlap import COLLECT_LAYOUT_JS
    page = browser.new_page(viewport={"width": 1080, "height": 1350})

    def run(body):
        page.set_content(HEAD + body)
        return overlap_problems(page.evaluate(COLLECT_LAYOUT_JS))
    return run


def test_browser_sees_borders_pseudo_elements_and_svg_lines(measure):
    label = '<span class="a" style="left:4px;top:20px">새 기준만 적용</span>'
    place = 'left:90px;top:300px;width:800px;height:400px'
    assert measure(f'<div class="a" style="{place};border-left:3px solid #ccf">{label}</div>')
    assert measure('<style>.p::before{content:"";position:absolute;left:0;top:0;width:3px;height:100%;background:#ccf}</style>'
                   f'<div class="a p" style="{place}">{label}</div>')
    assert measure(f'<svg class="a" style="{place}" width="800" height="400"><line x1="6" y1="0" x2="6" y2="300" stroke="#99f"/>'
                   '<text x="8" y="50">새 기준만 적용</text></svg>')
    assert measure(f'<div class="a" style="{place};border-left:3px solid #ccf">{label.replace("left:4px", "left:30px")}</div>') == []


def test_browser_ignores_a_line_hidden_behind_a_card(measure):
    assert measure('<div class="a" style="left:200px;top:200px;width:3px;height:600px;background:#99f"></div>'
                   '<div class="a" style="left:100px;top:300px;width:500px;height:120px;background:#fff">'
                   '<span class="a" style="left:60px;top:30px">카드 안 글자다</span></div>') == []


def test_background_circle_is_decoration(measure):
    assert measure('<div class="a" style="left:300px;top:100px;width:500px;height:500px;border-radius:50%;background:#fdd"></div>'
                   '<span class="a" style="left:200px;top:300px">최대 300만 원</span>') == []


def test_words_on_a_photo_are_caught():
    photo = box(0, 0, 1080, 600)
    layout = {"texts": [text(72, 140, 700, 200, "제목이다"), text(72, 700, 500, 740)], "lines": [], "boxes": [], "photos": [photo]}
    assert len(photo_problems(layout)) == 1 and "제목이다" in photo_problems(layout)[0]
    assert photo_problems({**layout, "texts": layout["texts"][1:]}) == []


TEMPLATES = Path(__file__).resolve().parents[1] / "guides" / "image-templates"


@pytest.mark.parametrize("name", ["period-bars", "photo-card"])
def test_templates_pass_their_own_rules(browser, name, tmp_path):
    from check_images import capture
    problems = capture(browser, TEMPLATES / f"{name}.html", tmp_path)["problems"]
    assert [x for x in problems if "Pretendard" not in x] == []  # the font needs the network


def test_wrapped_title_does_not_end_in_one_stray_word(browser):
    from check_images import WRAP_JS
    page = browser.new_page()
    page.set_content('<h1 style="width:900px;font:800 60px sans-serif"><span>생일 10월 1일, 2026년 대상자의 갱신 기간</span></h1>')
    lines = "[...document.querySelector('span').getClientRects()].map(r => r.width)"
    page.evaluate(WRAP_JS)
    widths = page.evaluate(lines)
    assert len(widths) == 2 and widths[-1] > widths[0] * 0.5


def test_wrapping_css_leaves_code_and_nowrap_alone(browser):
    from check_images import WRAP_JS
    page = browser.new_page()
    page.set_content('<style>*{font:30px/40px sans-serif;margin:0}</style><pre style="width:200px">가나다 라마바 사아자 차카타</pre>'
                     '<div style="width:200px;white-space:nowrap"><span>가나다 라마바 사아자 차카타</span></div>')
    page.evaluate(WRAP_JS)
    assert page.evaluate("[document.querySelector('pre').offsetHeight, document.querySelector('div').offsetHeight]") == [40, 40]


LINE = '<div class="a" style="left:200px;top:200px;width:3px;height:600px;background:#99f"></div>'


def test_gradient_card_hides_the_line_behind_it(measure):
    card = '<div class="a" style="left:100px;top:300px;width:500px;height:120px;background:linear-gradient({})"><span class="a" style="left:60px;top:30px">카드 안 글자다</span></div>'
    assert measure(LINE + card.format("#fff,#f3f1ff")) == []
    assert measure(LINE + card.format("rgba(255,255,255,.2),#f3f1ff"))


def test_pseudo_line_is_placed_with_its_margin(measure):
    css = '<style>.p::before{content:"";position:absolute;left:300px;margin-left:-250px;top:0;width:3px;height:100%;background:#ccf}</style>'
    host = '<div class="a p" style="left:100px;top:300px;width:800px;height:300px"><span class="a" style="left:{}px;top:30px">글자다</span></div>'
    assert measure(css + host.format(305)) == []
    assert measure(css + host.format(54))


def test_text_under_a_card_is_caught(measure):
    hidden = '<p class="a" style="left:200px;top:300px;margin:0">가려진 글자</p>'
    assert any("가려졌다" in p for p in measure(
        hidden + '<div class="a" style="left:100px;top:200px;width:500px;height:300px;background:#fff"></div>'))


def test_slanted_line_through_a_label_is_caught_unless_the_label_has_a_backing(measure):
    svg = ('<svg class="a" style="left:100px;top:300px" width="700" height="400"><line x1="0" y1="0" x2="600" y2="300" stroke="#66f" stroke-width="4"/>'
           '{}<text x="260" y="160">3파 고점</text></svg>')
    assert any("3파" in p for p in measure(svg.format("")))
    assert measure(svg.format('<rect x="250" y="125" width="140" height="50" fill="#fff"/>')) == []


def test_line_in_a_modern_colour_is_seen(measure):
    assert measure('<div class="a" style="left:90px;top:300px;width:800px;height:400px;border-left:3px solid color-mix(in srgb, red, blue)">'
                   '<span class="a" style="left:4px;top:20px">새 기준만 적용</span></div>')
