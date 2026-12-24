"""Turn plain-style (해라체, "~다.") sentence endings into polite "~요" for Instagram captions.

Covers the endings our posts use: past "~했다/있다" (ㅆ), present "~ㄴ다/는다", copula "~이다",
adjectives ("같다·많다·크다"), noun + "다", and numbers/units + "다" ("106km다"). A sentence whose
ending is not covered (e.g. other Latin letters right before "다") is dropped rather than guessed.
"""
from __future__ import annotations

import re

BASE, CHO, JUNG = 0xAC00, 588, 28
A, AE, YA, EO, E, YEO, O, WA, OE, U, WO, WI, EU, UI, I = 0, 1, 2, 4, 5, 6, 8, 9, 11, 13, 14, 16, 18, 19, 20
J_NIEUN, J_RIEUL, J_BIEUP, J_SSANG, J_HIEUT = 4, 8, 17, 20, 27
C_IEUNG, C_HIEUH = 11, 18

WORDS = {  # whole last word -> polite form (irregular or ambiguous ones)
    "아니다": "아니에요", "크다": "커요", "싸다": "싸요", "비싸다": "비싸요", "바쁘다": "바빠요",
    "아프다": "아파요", "나쁘다": "나빠요", "다르다": "달라요", "빠르다": "빨라요", "이르다": "일러요",
    "느리다": "느려요", "흐리다": "흐려요", "듣는다": "들어요", "묻는다": "물어요", "만든다": "만들어요",
    "연다": "열어요", "판다": "팔아요", "든다": "들어요", "건다": "걸어요", "안다": "알아요", "산다": "살아요",
    "그렇다": "그래요", "이렇다": "이래요", "저렇다": "저래요",
}
END_RE = re.compile(r"(?P<word>\S*다)(?P<par>\s*\([^()]*\))?(?P<dot>[.!])(?=\s|$)")
SENT_RE = re.compile(r".*?[.!?](?:\s+|$)|.+$")  # "3.7%" is not a sentence end
VOWEL_DIGITS = set("2459")  # 이·사·오·구 end in a vowel; 영·일·삼·육·칠·팔 and 십·백·천·만 do not
VOWEL_UNITS = ("km", "cm", "mm", "m", "kg", "g", "kWh", "Wh", "%")  # 킬로미터·그램·퍼센트 ...


def copula_after(token: str) -> str | None:
    """이에요/예요 after a number or unit, by how it is read aloud; None if unsure."""
    if token.endswith(VOWEL_UNITS):
        return "예요"
    if token[-1:].isdigit():
        if re.search(r"[A-Za-z]\d+$", token):  # EV3, B3: read in English, unsure
            return None
        if token.endswith("0"):
            return "이에요"
        return "예요" if token[-1] in VOWEL_DIGITS else "이에요"
    return None


def split(ch: str) -> tuple[int, int, int] | None:
    code = ord(ch) - BASE
    if not 0 <= code < 11172:
        return None
    return code // CHO, (code % CHO) // JUNG, code % JUNG


def join(cho: int, jung: int, jong: int = 0) -> str:
    return chr(BASE + cho * CHO + jung * JUNG + jong)


def bright(jung: int) -> bool:
    return jung in (A, O)


def vowel_stem(stem: str) -> str | None:
    """Stem ending in a vowel syllable + 아/어 → contracted form ("하"→"해", "보"→"봐")."""
    last = split(stem[-1])
    if not last or last[2]:
        return None
    cho, jung, _ = last
    head = stem[:-1]
    if cho == C_HIEUH and jung == A:
        return head + "해"
    if jung in (A, AE, EO, E, YEO, 3, 7):
        return stem
    if jung == EU:
        if cho == 5 and head:  # 르 irregular: 부르 -> 불러
            prev = split(head[-1])
            if prev and not prev[2]:
                return head[:-1] + join(prev[0], prev[1], J_RIEUL) + ("라" if bright(prev[1]) else "러")
        prev = split(head[-1]) if head else None
        return head + join(cho, A if prev and bright(prev[1]) else EO)
    contract = {O: WA, U: WO, OE: 10, I: YEO}
    if jung in contract:
        return head + join(cho, contract[jung])
    return stem + "어"


def consonant_stem(stem: str) -> str | None:
    last = split(stem[-1])
    if not last or not last[2]:
        return None
    cho, jung, jong = last
    if jong == J_BIEUP and stem[-1] not in "좁잡뽑씹업입":  # ㅂ irregular adjectives: 쉽 -> 쉬워
        return stem[:-1] + join(cho, jung) + "워"
    return stem + ("아" if bright(jung) else "어")


def polite_word(word: str) -> str | None:
    """`word` ends in 다; return it with a polite ending, or None if unsure."""
    for plain, polite in WORDS.items():
        if word == plain or (len(plain) > 2 and word.endswith(plain)):
            return word[: len(word) - len(plain)] + polite
    stem = word[:-1]
    if not stem:
        return None
    x = split(stem[-1])
    if x is None:
        tail = copula_after(stem)
        return stem + tail if tail else None
    cho, jung, jong = x
    if jong == J_SSANG:
        return stem + "어요"
    if stem.endswith("는") and len(stem) > 1:
        body = consonant_stem(stem[:-1])
        return body + "요" if body else None
    if jong == J_NIEUN:
        body = vowel_stem(stem[:-1] + join(cho, jung))
        return body + "요" if body else None
    if stem[-1] == "이" and len(stem) > 1:
        return stem + "에요"
    if jong:
        body = consonant_stem(stem)
        return body + "요" if body else None
    if cho == C_HIEUH and jung == A:
        return stem[:-1] + "해요"
    return stem + "예요"  # noun ending in a vowel + 다: 회의다 -> 회의예요


def polite_sentence(sentence: str) -> str | None:
    s = sentence.rstrip()
    if not s or s.endswith(("요.", "요!", "요?", "니다.", "니다!", "니다?")):
        return s
    m = END_RE.search(s)
    if not m or m.end() != len(s):
        return s if not re.search(r"다[.!]$", s) else None
    word = polite_word(m.group("word"))
    if word is None:
        return None
    return s[: m.start()] + word + (m.group("par") or "") + m.group("dot")


def polite(text: str) -> str:
    """Rewrite each sentence's ending; sentences that cannot be rewritten are left out."""
    out = [polite_sentence(part) for part in SENT_RE.findall(text.strip())]
    return " ".join(p for p in out if p)
