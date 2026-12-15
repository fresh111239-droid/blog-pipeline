import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import pytest  # noqa: E402

from build_upload import NAVER_FILE, TISTORY_FILE, build, parse, verify_pages  # noqa: E402

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")

MD = """# 서울 아파트 -0.01%

도입 문장이다. 핵심은 **-0.01%**다.

① 전국 0.03% 상승
② 서울 -0.01%

▍1. 지역별 변동률

| 구분 | 매매 |
|---|---|
| 서울 | -0.01 |

(출처: 한국부동산원)

==서울은 한 주 만에 하락으로 돌아섰다.==

1. **서울**: -0.01%였다.
2. **경기**: 0.02% 올랐다.

![지역별 표](./images/body-1.png)
*캡션 문장*

⚠️ 원문 1~9쪽만 확인했다.

※ 일반 정보다.

참고 출처
- 한국부동산원, 보도자료
- 연합뉴스, 기사

#서울아파트 #한국부동산원 #아파트전세
"""


def make_post(tmp_path: Path) -> Path:
    (tmp_path / "images").mkdir()
    (tmp_path / "images/body-1.png").write_bytes(PNG)
    (tmp_path / "images/thumbnail.png").write_bytes(PNG)
    (tmp_path / "final.md").write_text(MD, encoding="utf-8")
    return tmp_path


def test_parse_kinds():
    kinds = [b.kind for b in parse(MD)]
    assert kinds == ["title", "p", "summary", "summary", "h2", "table", "p", "hl", "olist", "image",
                     "warn", "note", "sources_head", "sources", "hashtags"]
    image = next(b for b in parse(MD) if b.kind == "image")
    assert image.caption == "캡션 문장"


def test_build_writes_both_files(tmp_path):
    folder = make_post(tmp_path)
    report = build(folder, "부동산")
    assert report["ok"], report["problems"]
    naver = (folder / NAVER_FILE).read_text(encoding="utf-8")
    tistory = (folder / TISTORY_FILE).read_text(encoding="utf-8")
    for page, expected_imgs in ((naver, 1), (tistory, 2)):
        body = page.split('<div id="body">', 1)[1]
        # 네이버는 대표 이미지를 넣지 않는다(본문 5MB 제한). 티스토리는 대표 + 본문.
        assert len(re.findall(r'<img src="data:image/png;base64,', body)) == expected_imgs
        assert "**" not in page and "[IMAGE :" not in page
        assert "<h1" not in body
    assert report["naver_body_bytes"] > 0
    naver_body = naver.split('<div id="body">', 1)[1].split("</div></div>")[0]
    assert "class=" not in naver_body and not re.search(r"<h[1-6]", naver_body)
    assert "<b>-0.01%</b>" in naver_body and "#서울아파트" in naver_body
    tistory_body = tistory.split('<div id="body">', 1)[1]
    assert "<h2>1. 지역별 변동률</h2>" in tistory_body and "<strong>-0.01%</strong>" in tistory_body
    assert "#서울아파트" not in tistory_body
    assert "서울아파트, 한국부동산원, 아파트전세" in tistory


def test_missing_image_fails(tmp_path):
    folder = make_post(tmp_path)
    (folder / "images/body-1.png").unlink()
    report = build(folder, "부동산")
    assert not report["ok"]
    assert any("body-1.png" in p for p in report["problems"])


def test_highlight_and_numbered_list_render(tmp_path):
    folder = make_post(tmp_path)
    assert build(folder, "부동산")["ok"]
    naver = (folder / NAVER_FILE).read_text(encoding="utf-8").split('<div id="body">', 1)[1]
    tistory = (folder / TISTORY_FILE).read_text(encoding="utf-8").split('<div id="body">', 1)[1]
    assert "==" not in naver and "==" not in tistory
    assert '<span style="background-color:#E4F7BE">서울은 한 주 만에 하락으로 돌아섰다.</span>' in naver
    assert "text-align:center" in naver.split("서울은 한 주 만에")[0].rsplit("<p", 1)[1]
    assert '<mark style="background-color:#E4F7BE;color:inherit">서울은 한 주 만에 하락으로 돌아섰다.</mark>' in tistory
    assert "① <b>서울</b>: -0.01%였다." in naver and "② <b>경기</b>: 0.02% 올랐다." in naver
    assert "<ol><li><strong>서울</strong>: -0.01%였다.</li><li><strong>경기</strong>" in tistory


def test_build_reports_its_own_checks(tmp_path):
    report = build(make_post(tmp_path), "부동산")
    assert report["ok"], report["problems"]
    assert report["checks"] == {"naver_imgs": 1, "tistory_imgs": 2, "leftovers": [], "card_images": 0}


GOOD_IMG = '<img src="data:image/png;base64,AAAA==">'


def page(body: str) -> str:
    return f'<html><div id="body">{body}</div></div><script></script></html>'


def test_verify_pages_catches_problems():
    ok_naver = page(f"<p>본문</p>{GOOD_IMG}")
    ok_tistory = page(f"<figure>{GOOD_IMG}</figure><p>본문</p>{GOOD_IMG}")
    problems, checks = verify_pages(ok_naver, ok_tistory, body_images=1, has_thumb=True, title="제목")
    assert problems == [] and checks["leftovers"] == []

    bad_naver = page(f'<p class="x">**굵게** ==형광== [IMAGE : 표]</p><h2>소제목</h2>{GOOD_IMG}{GOOD_IMG}')
    bad_tistory = page("<h1>제목</h1><p>#태그 #태그2</p>")
    problems, checks = verify_pages(bad_naver, bad_tistory, body_images=1, has_thumb=True, title="제목")
    text = " ".join(problems)
    for needle in ("네이버 <img 2개", "티스토리 <img 0개", "class=", "<h", "**", "==", "[IMAGE :", "<h1", "해시태그"):
        assert needle in text, needle


def test_verify_ignores_base64_padding():
    naver = page('<img src="data:image/png;base64,QUJD**==">')
    tistory = page('<img src="data:image/png;base64,QUJD">' * 2)
    problems, _ = verify_pages(naver, tistory, body_images=1, has_thumb=True, title="t")
    assert problems == []


def test_large_image_is_embedded_as_jpeg(tmp_path):
    image = pytest.importorskip("PIL.Image")
    folder = make_post(tmp_path)
    noise = image.frombytes("RGB", (900, 900), os.urandom(900 * 900 * 3))
    noise.save(folder / "images/thumbnail.png")
    assert (folder / "images/thumbnail.png").stat().st_size > 1_000_000
    report = build(folder, "부동산")
    assert report["ok"], report["problems"]
    tistory = (folder / TISTORY_FILE).read_text(encoding="utf-8")
    assert tistory.count("data:image/jpeg;base64,") == 1
    assert report["jpeg_images"] == ["images/thumbnail.png"]
    assert (folder / "images/thumbnail.png").stat().st_size > 1_000_000  # 원본 PNG는 그대로 둔다


def test_naver_body_uses_maruburi_and_tistory_leaves_fonts_to_the_skin(tmp_path):
    folder = make_post(tmp_path)
    assert build(folder, "부동산")["ok"]
    naver = (folder / NAVER_FILE).read_text(encoding="utf-8").split('<div id="body">', 1)[1]
    families = set(re.findall(r"font-family:([^;\"]+)", naver.split("</div></div>")[0]))
    assert families, "네이버 본문에 인라인 글꼴이 없다"
    assert all(f.lstrip("'\"").startswith(("마루부리", "MaruBuri")) for f in families), families
    assert "나눔고딕" not in naver
    tistory = (folder / TISTORY_FILE).read_text(encoding="utf-8").split('<div id="body">', 1)[1]
    assert "마루부리" not in tistory and "MaruBuri" not in tistory


RELATED = """이전 글도 보고 가세요
- [지난 글 하나](https://blog.naver.com/econote-333/111)
- [지난 글 둘](https://blog.naver.com/econote-333/222)
"""
NOTICE = """※ 일부 이미지는 AI를 활용한 연출 이미지로, 실제와 다를 수 있습니다.
문제 소지가 있는 경우 비밀댓글로 알려 주시면 확인 후 삭제 및 수정 조치하겠습니다.
"""


def test_related_lines_become_blocks_in_both_forms():
    one = parse("# 제목\n\n이전 글도 보고 가세요: [지난 글](https://blog.naver.com/a/1)\n\n※ 일반 정보다.\n")
    assert [b.kind for b in one] == ["title", "related", "note"]
    assert one[1].rows == (("지난 글", "https://blog.naver.com/a/1"),)
    many = parse("# 제목\n\n" + RELATED)
    assert [b.kind for b in many] == ["title", "related"]
    assert [u for _, u in many[1].rows] == ["https://blog.naver.com/econote-333/111", "https://blog.naver.com/econote-333/222"]


def test_ai_notice_is_one_block_of_two_lines():
    blocks = parse("# 제목\n\n#태그1 #태그2\n\n" + NOTICE)
    assert [b.kind for b in blocks] == ["title", "hashtags", "notice"]
    assert blocks[2].text.count("\n") == 1


def test_related_card_and_trailing_notice_in_both_pages(tmp_path):
    folder = make_post(tmp_path)
    (folder / "images/_cards").mkdir()
    (folder / "images/_cards/card-1.jpg").write_bytes(PNG)
    (folder / "link_cards.json").write_text(
        '[{"url":"https://blog.naver.com/econote-333/111","title":"카드 제목","description":"카드 설명",'
        '"image":"images/_cards/card-1.jpg","domain":"blog.naver.com"}]', encoding="utf-8")
    text = MD.replace("※ 일반 정보다.", RELATED + "\n※ 일반 정보다.") + "\n" + NOTICE
    (folder / "final.md").write_text(text, encoding="utf-8")
    report = build(folder, "부동산")
    assert report["ok"], report["problems"]
    assert report["checks"]["card_images"] == 1
    naver = (folder / NAVER_FILE).read_text(encoding="utf-8")
    tistory = (folder / TISTORY_FILE).read_text(encoding="utf-8")
    for page in (naver, tistory):
        assert "카드 제목" in page and "blog.naver.com" in page
        assert 'href="https://blog.naver.com/econote-333/111"' in page
        assert "AI를 활용한 연출 이미지" in page
    # 안내문은 네이버 본문 맨 끝(해시태그 뒤)에 있고, 글자 링크 목록은 남지 않는다
    assert naver.index("#서울아파트") < naver.index("AI를 활용한 연출 이미지")
    assert "· [지난 글" not in naver
