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

① 전국: 0.03% 상승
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
    assert '<b><span style="color:#1f5fbf">-0.01%</span></b>' in naver_body and "#서울아파트" in naver_body
    tistory_body = tistory.split('<div id="body">', 1)[1]
    assert ">1. 지역별 변동률</h2>" in tistory_body and '<strong><span style="color:#1f5fbf">-0.01%</span></strong>' in tistory_body
    assert "#서울아파트" not in tistory_body
    assert "서울아파트, 한국부동산원, 아파트전세" in tistory


def test_summary_box_has_a_title_and_bold_labels(tmp_path):
    folder = make_post(tmp_path)
    assert build(folder, "부동산")["ok"]
    for name, tag in ((NAVER_FILE, "b"), (TISTORY_FILE, "strong")):
        body = (folder / name).read_text(encoding="utf-8").split('<div id="body">', 1)[1]
        assert body.count("바쁘면 이것만") == 1
        assert f"① <{tag}>전국</{tag}>: 0.03% 상승" in body
        assert "② 서울 -0.01%" in body  # a line without a label is kept as it is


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
    hl_p = tistory.split("서울은 한 주 만에 하락으로 돌아섰다.</p>")[0].rsplit("<p", 1)[1]
    assert "background-color:#E4F7BE" in hl_p and "<mark" not in hl_p
    assert '<b>①</b></span> <b><span style="color:#1f5fbf">서울</span></b>: -0.01%였다.' in naver
    assert '<b>②</b></span> <b><span style="color:#1f5fbf">경기</span></b>: 0.02% 올랐다.' in naver
    assert '<ol style="' in tistory and '<strong><span style="color:#1f5fbf">서울</span></strong>: -0.01%였다.</li>' in tistory


def test_build_reports_its_own_checks(tmp_path):
    report = build(make_post(tmp_path), "부동산")
    assert report["ok"], report["problems"]
    assert report["checks"] == {"naver_imgs": 1, "tistory_imgs": 2, "leftovers": []}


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


NOTICE = """※ 일부 이미지는 AI를 활용한 연출 이미지로, 실제와 다를 수 있습니다.
문제 소지가 있는 경우 비밀댓글로 알려 주시면 확인 후 삭제 및 수정 조치하겠습니다.
"""


def test_ai_notice_is_one_block_of_two_lines():
    blocks = parse("# 제목\n\n#태그1 #태그2\n\n" + NOTICE)
    assert [b.kind for b in blocks] == ["title", "hashtags", "notice"]
    assert blocks[2].text.count("\n") == 1


def test_ai_notice_comes_last_in_both_pages(tmp_path):
    folder = make_post(tmp_path)
    (folder / "final.md").write_text(MD + "\n" + NOTICE, encoding="utf-8")
    report = build(folder, "부동산")
    assert report["ok"], report["problems"]
    for name in (NAVER_FILE, TISTORY_FILE):
        page = (folder / name).read_text(encoding="utf-8")
        assert "AI를 활용한 연출 이미지" in page and "비밀댓글" in page
    naver = (folder / NAVER_FILE).read_text(encoding="utf-8")
    assert naver.index("#서울아파트") < naver.index("AI를 활용한 연출 이미지")
    assert naver.index("일반 정보다") < naver.index("AI를 활용한 연출 이미지")


def test_related_link_line_only_in_naver_file(tmp_path):
    folder = make_post(tmp_path)
    link = "https://blog.naver.com/econote-333/111"
    text = MD.replace("※ 일반 정보다.", f"[지난 글 제목]({link})\n\n※ 일반 정보다.")
    (folder / "final.md").write_text(text, encoding="utf-8")
    assert build(folder, "부동산")["ok"]
    naver = (folder / NAVER_FILE).read_text(encoding="utf-8")
    tistory = (folder / TISTORY_FILE).read_text(encoding="utf-8")
    assert link in naver
    assert link not in tistory
    assert "일반 정보다" in tistory  # 다른 문장은 그대로


def test_readability_rendering():
    # 2026-12-25 사용자 결정: 문장마다 줄바꿈하지 않고 final.md의 문단·줄바꿈을 따른다.
    # 출처 괄호 줄은 작은 회색, 티스토리 간격은 본문에 직접, 네이버 소제목 막대는 검은색(2026-12-21)
    from build_upload import naver_body, tistory_body, parse, sentences, LABEL_RE
    md = ("# 제목\n\n▍1. 소제목\n\n첫 문장이다. 같은 이야기의 둘째 문장이다.\n새 줄에서 시작한다.\n\n"
          "(BLS, 2026년 12월 10일)\n\n- 뉴욕(동부시간): 오전 8시 30분이다.\n")
    blocks = parse(md)
    assert sentences("앞 줄이다. **굵은 말\n이어진다.** 뒤 문장이다.") == ["앞 줄이다. **굵은 말 이어진다.** 뒤 문장이다."]
    naver = naver_body(blocks, Path("."))
    assert "font-size:22px" in naver and "▍1. 소제목" in naver and "▍</span>" not in naver
    assert ">첫 문장이다. 같은 이야기의 둘째 문장이다.</p><p" in naver
    assert ">새 줄에서 시작한다.</p>" in naver
    assert "font-size:13px" in naver.split("(BLS, 2026년 12월 10일)")[0].rsplit("<p", 1)[1]
    assert "<b>뉴욕(동부시간)</b>: 오전 8시 30분이다." in naver
    tistory = tistory_body(blocks, Path("."), None, "제목")
    assert '<p style="margin:0 0 28px;line-height:1.9">첫 문장이다. 같은 이야기의 둘째 문장이다.<br>새 줄에서 시작한다.</p>' in tistory
    assert '<h2 style="margin:64px 0 24px' in tistory
    assert LABEL_RE.match("**서울**: 값") is None


TISTORY_MD = """# 한국부동산원 기준 서울 아파트 매매 변동률은 얼마인가

서울은 -0.01%다.

▍표로 본 전국과 서울

전국은 0.03% 올랐다.

참고 출처
- 한국부동산원, 보도자료

#아파트매매 #변동률
"""


def test_tistory_page_uses_its_own_article(tmp_path):
    folder = make_post(tmp_path)
    (folder / "final.md").write_text(MD + "\n※ 일부 이미지는 AI를 활용한 연출 이미지로, 실제와 다를 수 있습니다.\n", encoding="utf-8")
    assert build(folder, "부동산")["tistory_source"] == "final.md"
    (folder / "tistory.md").write_text(TISTORY_MD, encoding="utf-8")
    report = build(folder, "부동산")
    assert report["ok"], report["problems"]
    assert report["tistory_source"] == "tistory.md" and report["checks"]["tistory_imgs"] == 1  # thumbnail only
    page = (folder / TISTORY_FILE).read_text(encoding="utf-8")
    assert "얼마인가" in page and "지역별 변동률" not in page and "아파트매매, 변동률" in page
    assert "일부 이미지는 AI" in page  # carried over from final.md
    assert "지역별 변동률" in (folder / NAVER_FILE).read_text(encoding="utf-8")


def test_own_check_stays_out_of_the_copied_body(tmp_path):
    folder = make_post(tmp_path)
    plan = {"own_check": [{"what": "앱 <화면> 캡처", "where": "1번 아래"}],
            "related": [{"title": "지난 글", "url": "https://blog.naver.com/a/1"}]}
    (folder / "keywords.json").write_text(__import__("json").dumps(plan), encoding="utf-8")
    assert build(folder, "부동산")["ok"]
    info, body = (folder / NAVER_FILE).read_text(encoding="utf-8").split('<div id="body">', 1)
    assert "앱 &lt;화면&gt; 캡처" in info and "올린 뒤 이어 주기" in info
    assert "캡처" not in body and "이어 주기" not in body


def test_cover_line_in_the_article_is_not_embedded_twice(tmp_path):
    folder = make_post(tmp_path)
    cover = "![대표 이미지](./images/thumbnail.png)\n\n▍"
    (folder / "final.md").write_text(MD.replace("▍", cover, 1), encoding="utf-8")
    (folder / "tistory.md").write_text(TISTORY_MD.replace("▍", cover, 1), encoding="utf-8")
    report = build(folder, "부동산")
    assert report["ok"], report["problems"]
    assert report["cover_lines_removed"] == 2
    assert report["checks"]["naver_imgs"] == 1 and report["checks"]["tistory_imgs"] == 1
