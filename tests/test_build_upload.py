import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from build_upload import NAVER_FILE, TISTORY_FILE, build, parse  # noqa: E402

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
    assert kinds == ["title", "p", "summary", "summary", "h2", "table", "p", "image",
                     "warn", "note", "sources_head", "sources", "hashtags"]
    image = next(b for b in parse(MD) if b.kind == "image")
    assert image.caption == "캡션 문장"


def test_build_writes_both_files(tmp_path):
    folder = make_post(tmp_path)
    report = build(folder, "부동산")
    assert report["ok"], report["problems"]
    naver = (folder / NAVER_FILE).read_text(encoding="utf-8")
    tistory = (folder / TISTORY_FILE).read_text(encoding="utf-8")
    for page in (naver, tistory):
        body = page.split('<div id="body">', 1)[1]
        assert len(re.findall(r'<img src="data:image/png;base64,', body)) == 2
        assert "**" not in page and "[IMAGE :" not in page
        assert "<h1" not in body
    naver_body = naver.split('<div id="body">', 1)[1].split("</div></div>")[0]
    assert "class=" not in naver_body and not re.search(r"<h[1-6]", naver_body)
    assert '<b><span style="background-color:#FFF2A8">-0.01%</span></b>' in naver_body and "#서울아파트" in naver_body
    tistory_body = tistory.split('<div id="body">', 1)[1]
    assert "<h2>1. 지역별 변동률</h2>" in tistory_body and '<strong><mark style="background-color:#FFF2A8;color:inherit">-0.01%</mark></strong>' in tistory_body
    assert "#서울아파트" not in tistory_body
    assert "서울아파트, 한국부동산원, 아파트전세" in tistory


def test_missing_image_fails(tmp_path):
    folder = make_post(tmp_path)
    (folder / "images/body-1.png").unlink()
    report = build(folder, "부동산")
    assert not report["ok"]
    assert any("body-1.png" in p for p in report["problems"])
