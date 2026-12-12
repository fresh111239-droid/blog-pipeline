import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from fetch_doc import extract, find_snippets, safe_name  # noqa: E402


def make_hwpx(path: Path) -> None:
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/hwp+zip")
        z.writestr("Contents/section0.xml",
                   '<hs:sec><hp:p><hp:run><hp:t>임대보증금 1,234만원</hp:t></hp:run></hp:p>'
                   '<hp:p><hp:t>월임대료 12만원</hp:t></hp:p></hs:sec>')
        z.writestr("Contents/section1.xml", "<hs:sec><hp:p><hp:t>둘째 구역</hp:t></hp:p></hs:sec>")


def test_hwpx_text_extracted_in_section_order(tmp_path):
    f = tmp_path / "공고.hwpx"
    make_hwpx(f)
    kind, pages = extract(f)
    assert kind == "hwpx"
    text = pages[0]
    assert "임대보증금 1,234만원" in text and "월임대료 12만원" in text
    assert text.index("월임대료") < text.index("둘째 구역")


def test_snippets_report_page_numbers():
    hits = find_snippets(["첫 쪽", "둘째 쪽 금리 3.5%"], "금리")
    assert hits == [{"page": 2, "text": "둘째 쪽 금리 3.5%"}]


def test_safe_name_strips_path_characters():
    assert safe_name('a/b:c*?"<>|.pdf') == "a_b_c______.pdf"
