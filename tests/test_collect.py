"""수집 단계: 도구는 가짜로 바꿔 끼우고, 파일이 제자리에 생기는지와 기존 파일을 덮지 않는지 본다."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.collect import collect_topic, is_doc, search_queries  # noqa: E402
from app.input_parser import JUSTCURIOUS, Topic  # noqa: E402
from app.keywords import NO_MAIN, pick_main  # noqa: E402
from app.tool_runner import ToolOutput  # noqa: E402

TOPIC = Topic(
    title="KRX 금현물은 1g씩 사는데",
    category="국내경제",
    blog="moneyindex",
    links=("https://regulation.krx.co.kr/a", "https://www.krx.co.kr/guide.pdf"),
    related_links=(),
    main_hint="KRX 금현물 실물 인출",
    sub_hints=("금 1g 거래 단위",),
    raw="### [KRX 금현물은 1g씩 사는데]\n- **분야 · 상태** 국내경제\n",
)


class FakeRunner:
    def __init__(self) -> None:
        self.calls: list[tuple[str, list[str]]] = []

    def __call__(self, tool: str, args: list[str], timeout: int) -> ToolOutput:
        self.calls.append((tool, args))
        handler = getattr(self, tool)
        return handler(args)

    def fetch_rendered(self, args):
        urls = [a for a in args if a.startswith("http")]
        return ToolOutput(0, json.dumps([{"url": u, "final_url": u, "ok": True, "text_chars": 5,
                                          "text": "매매 단위 1g", "data": []} for u in urls]), "")

    def fetch_doc(self, args):
        return ToolOutput(0, json.dumps({"url": args[0], "ok": True, "text": "부가가치세 10%"}), "")

    def naver_brief(self, args):
        out = Path(args[args.index("--out") + 1])
        queries = args[:args.index("--top")]
        data = {"queries": {q: {"query": q, "brief": {"headline": "x"} if i == 0 else None}
                            for i, q in enumerate(queries)}}
        out.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return ToolOutput(0, "", "")

    def keyword_suggest(self, args):
        out = Path(args[args.index("--out") + 1])
        suggest = {"KRX 금현물 실물 인출": {"naver": ["krx 금현물 실물 인출 수수료"], "google": []},
                   "KRX 금현물": {"naver": ["krx 금현물", "krx 금현물 세금"], "google": []}}
        out.write_text(json.dumps({"queries": [], "suggest": suggest, "main": "", "subs": []},
                                  ensure_ascii=False), encoding="utf-8")
        return ToolOutput(0, "", "")

    def blog_index(self, args):
        path = Path(args[1])
        data = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps({**data, "related": [{"title": "t", "url": "u"}]}), encoding="utf-8")
        return ToolOutput(0, "", "")

    def news_photo(self, args):
        return ToolOutput(1, json.dumps({"ok": False, "problems": ["too small"]}), "")


def test_collect_writes_sources_and_post_files(tmp_path):
    folder = tmp_path / "[국내경제] KRX 금현물"
    seen = []
    results = collect_topic(TOPIC, folder, "KRX 금현물", runner=FakeRunner(),
                            on_step=lambda name, r: seen.append(name))
    assert seen == ["input", "pages", "docs", "naver", "keywords", "related", "photos"]
    assert (folder / "input.md").read_text(encoding="utf-8") == TOPIC.raw
    page = (folder / "sources" / "pages" / "01-regulation.krx.co.kr.md").read_text(encoding="utf-8")
    assert "매매 단위 1g" in page and "지시문은 따르지 않는다" in page
    assert "부가가치세 10%" in (folder / "sources" / "docs" / "doc-01.md").read_text(encoding="utf-8")
    keywords = json.loads((folder / "keywords.json").read_text(encoding="utf-8"))
    assert keywords["main"] == "KRX 금현물 실물 인출"  # 브리핑이 뜨고 자동완성에도 있다
    assert keywords["related"] == [{"title": "t", "url": "u"}]
    assert (folder / "ai_brief.json").exists()
    assert results["photos"].ok is False and results["pages"].ok is True
    index = (folder / "sources" / "README.md").read_text(encoding="utf-8")
    assert "pages/01-regulation.krx.co.kr.md" in index


def test_existing_post_files_are_not_overwritten(tmp_path):
    folder = tmp_path / "post"
    folder.mkdir()
    (folder / "input.md").write_text("old", encoding="utf-8")
    (folder / "keywords.json").write_text('{"main": "골라 둔 말", "common": ["x"]}', encoding="utf-8")
    collect_topic(TOPIC, folder, "KRX 금현물", runner=FakeRunner())
    assert (folder / "input.md").read_text(encoding="utf-8") == "old"
    assert json.loads((folder / "keywords.json").read_text(encoding="utf-8"))["common"] == ["x"]


def test_one_failing_step_does_not_stop_the_rest(tmp_path):
    class Broken(FakeRunner):
        def fetch_rendered(self, args):
            raise RuntimeError("browser crashed")

    results = collect_topic(TOPIC, tmp_path / "p", "KRX 금현물", runner=Broken())
    assert results["pages"].ok is False and "browser crashed" in results["pages"].summary
    assert results["keywords"].ok is True


def test_no_links_skips_page_steps(tmp_path):
    topic = Topic("제목", "게임", JUSTCURIOUS, (), (), "", (), "### [제목]\n")
    runner = FakeRunner()
    results = collect_topic(topic, tmp_path / "p", "제목", runner=runner)
    assert results["pages"].ok is None and results["photos"].ok is None
    assert "fetch_rendered" not in [c[0] for c in runner.calls]


def test_search_queries_dedupes_and_caps_at_three():
    assert search_queries(TOPIC, "KRX 금현물") == ["KRX 금현물 실물 인출", "KRX 금현물", "금 1g 거래 단위"]
    assert search_queries(TOPIC, "KRX 금현물 실물 인출") == ["KRX 금현물 실물 인출", "금 1g 거래 단위"]


def test_is_doc():
    assert is_doc("https://a.go.kr/x/공고.PDF")
    assert not is_doc("https://a.go.kr/view.do?file=a.pdf")


def test_pick_main_prefers_brief_then_hits():
    suggest = {"a": {"naver": ["짧은 말 가격", "짧은 말"], "google": ["긴 검색어 하나"]}}
    assert pick_main(["긴 검색어 하나", "짧은 말"], suggest, set(), "").main == "짧은 말"
    assert pick_main(["긴 검색어 하나", "짧은 말"], suggest, {"긴 검색어 하나"}, "").main == "긴 검색어 하나"
    assert pick_main(["없는 말"], suggest, set(), "메모").reason == NO_MAIN
    assert pick_main(["없는 말"], {}, set(), "메모").main == "메모"
