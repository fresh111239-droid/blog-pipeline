"""Small Korean term helpers for keyword research (no morphological analyser needed).

Used by naver_brief.py to find the words that several top blog titles share and the words an
AI 브리핑 uses in its headings. The output is a candidate list only: the orchestrator picks the
terms that research.md can actually answer (seo-guide 4-4).
"""
import re

TOKEN_RE = re.compile(r"[가-힣A-Za-z0-9][가-힣A-Za-z0-9.+\-]*")
# Longest first, so "에서는" is tried before "에서" and "는".
STRONG_PARTICLES = ("에서는", "으로는", "에서", "으로", "까지", "부터", "에는", "보다", "처럼", "은", "는", "을", "를")
# These end real nouns too (닌텐도, 인도, 프로), so they are cut only when the stem shows up on its own.
WEAK_PARTICLES = ("이", "가", "의", "에", "도", "로", "와", "과", "만")
MIN_STEM = 2


def strip_particle(token: str, known: frozenset | set = frozenset()) -> str:
    """Drop one trailing particle when at least two characters remain ("기록이" -> "기록").

    Weak particles (이·가·도 ...) are dropped only if the stem is in `known` (words seen without it).
    """
    if not re.fullmatch(r"[가-힣]+", token) or len(token) < 3:
        return token
    for particle in STRONG_PARTICLES:
        if token.endswith(particle) and len(token) - len(particle) >= MIN_STEM:
            return token[: -len(particle)]
    for particle in WEAK_PARTICLES:
        stem = token[: -len(particle)]
        if token.endswith(particle) and len(stem) >= MIN_STEM and stem in known:
            return stem
    return token


def raw_tokens(text: str) -> list[str]:
    """Words as written: numbers like 1,468.95km kept whole, edge dots and dashes trimmed."""
    text = re.sub(r"(?<=\d),(?=\d)", "", text)
    return [t for t in (m.strip(".+-") for m in TOKEN_RE.findall(text)) if t]


def tokenize(text: str, known: frozenset | set = frozenset()) -> list[str]:
    """Words of a title or sentence: particles removed, one-letter and number-only tokens dropped."""
    return [token for token in (strip_particle(raw, known) for raw in raw_tokens(text))
            if len(token) >= MIN_STEM and not token.isdigit()]


def known_stems(texts: list[str]) -> set[str]:
    """All words of a text set, as written: a stem seen alone proves "<stem>이/가/도" is stem + particle."""
    return {raw for text in texts for raw in raw_tokens(text)}


def squash(text: str) -> str:
    return re.sub(r"[\s\-·.,/]", "", text).lower()


def is_query_word(term: str, queries: list[str]) -> bool:
    """True when the term is just a piece of what the reader typed (it is not new information)."""
    t = squash(term)
    return any(t in squash(q) or squash(q) in t for q in queries if squash(q))


def common_terms(titles: list[str], queries: list[str] = (), min_docs: int = 3) -> list[tuple[str, int]]:
    """Terms found in at least `min_docs` different titles, most shared first (ties: first seen)."""
    counts: dict[str, int] = {}
    known = known_stems(titles)
    for title in titles:
        for term in dict.fromkeys(tokenize(title, known)):  # once per title
            counts[term] = counts.get(term, 0) + 1
    ranked = [(t, n) for t, n in counts.items() if n >= min_docs and not is_query_word(t, list(queries))]
    order = {t: i for i, t in enumerate(counts)}
    return sorted(ranked, key=lambda item: (-item[1], order[item[0]]))


def heading_terms(headings: list[str], queries: list[str] = ()) -> list[str]:
    """Distinct words used in AI 브리핑 headings, without the words of the query itself."""
    seen: dict[str, None] = {}
    known = known_stems(headings)
    for heading in headings:
        for term in tokenize(heading, known):
            if not is_query_word(term, list(queries)):
                seen.setdefault(term)
    return list(seen)
