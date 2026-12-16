"""keywords.json의 `main`을 규칙으로 고른다(CLAUDE.md "검색어 확인").

- 자동완성에 나온 검색어만 후보다(post_stats가 같은 기준으로 잰다).
- AI 브리핑이 뜨는 검색어를 우선하고, 같으면 자동완성에 더 많이 나온 쪽.
- `subs`·`common`·`brief`는 research.md가 답할 수 있는지 봐야 하므로 여기서 고르지 않는다.
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass

from app.config import TOOLS

sys.path.insert(0, str(TOOLS))

from post_stats import in_suggestions  # noqa: E402

NO_MAIN = "후보 검색어가 자동완성에 없어 비워 둔다(다음 단계에서 고른다)"
NO_SUGGEST = "자동완성 결과가 없어 입력 메모의 주 검색어를 쓴다"


@dataclass(frozen=True)
class MainChoice:
    main: str
    reason: str


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text).lower()


def all_suggestions(suggest: dict) -> list[str]:
    return [s for entry in suggest.values() if isinstance(entry, dict)
            for source in ("naver", "google") for s in entry.get(source, []) if isinstance(s, str)]


def queries_with_brief(ai_brief: dict) -> set[str]:
    return {q for q, item in (ai_brief.get("queries") or {}).items()
            if isinstance(item, dict) and item.get("brief")}


def pick_main(queries: list[str], suggest: dict, briefed: set[str], input_main: str) -> MainChoice:
    found = all_suggestions(suggest)
    if not found:
        return MainChoice(input_main, NO_SUGGEST)
    scored = []
    for order, query in enumerate(queries):
        if not in_suggestions(query, found):
            continue
        hits = sum(_squash(query) in _squash(s) for s in found)
        scored.append((query in briefed, hits, -order, query))
    if not scored:
        return MainChoice("", NO_MAIN)
    has_brief, hits, _, best = max(scored)
    why = "AI 브리핑이 뜨는 검색어" if has_brief else "AI 브리핑은 없고 자동완성에 가장 많이 나온 검색어"
    return MainChoice(best, f"{why}(자동완성 {hits}건)")


def with_choice(keywords: dict, choice: MainChoice, input_main: str, input_subs: list[str]) -> dict:
    """keyword_suggest가 쓴 내용에 고른 결과를 더한 새 dict. 이미 고른 main은 바꾸지 않는다."""
    keep = bool(keywords.get("main"))
    return {
        **keywords,
        "main": keywords["main"] if keep else choice.main,
        "main_reason": keywords.get("main_reason", "") if keep else choice.reason,
        "input_main": input_main,
        "input_subs": input_subs,
    }
