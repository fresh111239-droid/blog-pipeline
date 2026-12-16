"""홈페이지 화면: 올리기 검사, 다른 사이트에서 온 요청 차단, output/ 밖 파일 차단."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app import config, server  # noqa: E402

MD = "# 2031-01-02 | moneyindex 취재 데이터\n\n## 최우선 글감\n\n### [시험 글감]\n\n- **분류·상태** 부동산 · 테스트\n"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    out = tmp_path / "output"
    monkeypatch.setattr(config, "OUTPUT", out)
    monkeypatch.setattr(config, "UPLOAD_DIR", out / "_uploads")
    monkeypatch.setattr(config, "INPUT_DIR", tmp_path / "daliymdfile")
    monkeypatch.setattr(config, "USER_IMAGES", tmp_path / "user-images")
    submitted = []
    monkeypatch.setattr(server.jobs, "submit", lambda date, i: submitted.append((date, i)) or True)
    monkeypatch.setattr(server.jobs, "has_pending", lambda date: False)
    c = TestClient(server.app, base_url="http://127.0.0.1:8000")
    c.submitted = submitted
    return c


def test_upload_then_day_page_lists_topic(client):
    res = client.post("/upload", files={"file": ("in.md", MD.encode("utf-8"))}, follow_redirects=False)
    assert res.status_code == 303 and res.headers["location"] == "/day/2031-01-02"
    page = client.get("/day/2031-01-02").text
    assert "시험 글감" in page and "[부동산] 시험 글감" in page


def test_upload_rejects_non_md_and_missing_date(client):
    res = client.post("/upload", files={"file": ("a.txt", b"x")}, follow_redirects=False)
    assert "error=" in res.headers["location"]
    res = client.post("/upload", files={"file": ("a.md", "제목 없음".encode())}, follow_redirects=False)
    assert "error=" in res.headers["location"]


def test_collect_submits_all_topics(client):
    client.post("/upload", files={"file": ("in.md", MD.encode("utf-8"))})
    res = client.post("/day/2031-01-02/collect", data={"index": "all"}, follow_redirects=False)
    assert res.status_code == 303 and client.submitted == [("2031-01-02", 0)]


def test_collect_from_other_site_is_refused(client):
    client.post("/upload", files={"file": ("in.md", MD.encode("utf-8"))})
    res = client.post("/day/2031-01-02/collect", data={"index": "all"},
                      headers={"origin": "https://evil.example"})
    assert res.status_code == 403 and client.submitted == []


def test_unknown_date_is_404(client):
    assert client.get("/day/2031-01-03").status_code == 404
    assert client.get("/day/../etc").status_code == 404


def test_files_only_inside_output(client, tmp_path):
    (tmp_path / "secret.txt").write_text("x", encoding="utf-8")
    inside = config.OUTPUT / "a" / "b.md"
    inside.parent.mkdir(parents=True)
    inside.write_text("자료", encoding="utf-8")
    assert client.get("/files/a/b.md").text == "자료"
    assert client.get("/files/../secret.txt").status_code == 404
    assert client.get("/files/..%2Fsecret.txt").status_code == 404


def test_topic_page_renders_before_collect(client):
    client.post("/upload", files={"file": ("in.md", MD.encode("utf-8"))})
    page = client.get("/day/2031-01-02/topic/0")
    assert page.status_code == 200 and "아직 없습니다" in page.text
