"""Small Korean term helpers for keyword research (no morphological analyser needed).

Used by naver_brief.py to find the words that several top blog titles share and the words an
AI 브리핑 uses in its headings. The output is a candidate list only: the orchestrator picks the
terms that research.md can actually answer (seo-guide 4-4).
"""
import re

TOKEN_RE = re.compile(r"[가-힣A-Za-z0-9][가-힣A-Za-z0-9.+\-]*")
# Longest first, so "에서는" is tried before "에서" and "는".
PARTICLES = ("에서는", "으로는", "에서", "으로", "까지", "부터", "에는", "보다", "처럼",
             "은", "는", "이", "가", "을", "를", "의", "에", "도", "로", "와", "과", "만")
MIN_STEM = 2


def strip_particle(token: str) -> str:
    """Drop one trailing particle when at least two characters remain ("기록이" -> "기록")."""
    if not re.fullmatch(r"[가-힣]+", token) or len(token) < 3:
        return token
    for particle in PARTICLES:
        if token.endswith(particle) and len(token) - len(particle) >= MIN_STEM:
            return token[: -len(particle)]
    return token


def tokenize(text: str) -> list[str]:
    """Words of a title or sentence: particles removed, one-letter and number-only tokens dropped."""
    out = []
    for raw in TOKEN_RE.findall(text):
        token = strip_particle(raw.strip(".+-"))
        if len(token) >= MIN_STEM and not token.isdigit():
            out.append(token)
    return out


def squash(text: str) -> str:
    return re.sub(r"[\s\-·.,/]", "", text).lower()


def is_query_word(term: str, queries: list[str]) -> bool:
    """True when the term is just a piece of what the reader typed (it is not new information)."""
    t = squash(term)
    return any(t in squash(q) or squash(q) in t for q in queries if squash(q))


def common_terms(titles: list[str], queries: list[str] = (), min_docs: int = 3) -> list[tuple[str, int]]:
    """Terms found in at least `min_docs` different titles, most shared first (ties: first seen)."""
    counts: dict[str, int] = {}
    for title in titles:
        for term in dict.fromkeys(tokenize(title)):  # once per title
            counts[term] = counts.get(term, 0) + 1
    ranked = [(t, n) for t, n in counts.items() if n >= min_docs and not is_query_word(t, list(queries))]
    order = {t: i for i, t in enumerate(counts)}
    return sorted(ranked, key=lambda item: (-item[1], order[item[0]]))


def heading_terms(headings: list[str], queries: list[str] = ()) -> list[str]:
    """Distinct words used in AI 브리핑 headings, without the words of the query itself."""
    seen: dict[str, None] = {}
    for heading in headings:
        for term in tokenize(heading):
            if not is_query_word(term, list(queries)):
                seen.setdefault(term)
    return list(seen)
