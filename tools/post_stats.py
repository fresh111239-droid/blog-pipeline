"""Measure a draft against style-guide 7-4 and 9-3.

Usage: python tools/post_stats.py output/.../draft.md
Body = lines after the title up to the "참고 출처" line, image lines removed.
Checks body length (BODY_MIN..BODY_MAX), bold and ==highlight== usage, section count,
image count, that every "참고 출처" item carries a markdown link to the original,
that the hashtag line has HASHTAG_COUNT tags that all appear in the title or body
(spaces ignored), and that no relative date ("어제", "이번 주", "올해") is used
(style-guide 0·5장).
Keyword map: keywords.json next to the draft (main + 2~3 subs chosen from
autocomplete, tools/keyword_suggest.py). The main keyword must open the title
(first 10 chars, once), appear in the intro and 2~6 times in the body; each sub
must appear and at least one 소제목 must carry the main or a sub keyword.
A missing keywords.json is a problem.
Every post carries a three-line summary (① ② ③) under the intro for busy readers (style-guide 5-1),
at most one line of which may repeat the intro. Sentences that only pass on what a source said stay
under VOICE_SHARE_MAX (style-guide 1-7), and the cover image is not placed in the body.
Prints one JSON object and exits 1 when a limit is broken, so the
orchestrator can use it at gate F. A short body is fixed by adding
research.md content, never by padding (style-guide 7-4).
"""
import json
import re
import sys
from pathlib import Path

BODY_MIN = 2000  # 2026-12-18 사용자 결정: 본문 2,000자 이상 (이전 3,000자)
BODY_MAX = 2500  # 2026-12-18 사용자 결정: 상한 2,500자 (이전 3,500자)
IMAGES_MAX = 10
BOLD_MAX = 8
BOLD_SPAN_MAX = 30
HL_MAX = 4
HL_SPAN_MAX = 60
SECTIONS_MIN = 3
SECTIONS_MAX = 4
# seo-guide 2-2·4-2: main keyword in the title's first 10 chars, 2~6 times in the body (2026-12-18: the body
# is 2,000~2,500 chars now; 7+ is the 반복 의심 line), 2~3 sub keywords from autocomplete.
TITLE_KEYWORD_POS = 10
KEYWORD_USES_MIN = 2
KEYWORD_USES_MAX = 6
SUBS_MIN = 2
SUBS_MAX = 3
# seo-guide 4-4: words top blogs share (`common`), words the AI 브리핑 uses (`brief`), earlier posts to link (`related`).
RELATED_MAX = 3  # blog_index.py related gives up to 3
# style-guide 6-3 (2026-12-31): the shape of the post, chosen per topic and written in keywords.json `form`.
FORMS = ("비교형", "따라 하기형", "계산형", "일정형", "질문답형")
OWN_CHECK_MAX = 2
# style-guide 5-1 (2026-12-31 사용자 결정): three lines under the intro, "① 이름: 내용".
SUMMARY_MARKS = "①②③"
SUMMARY_LINE_MAX = 60
CIRCLED_LINE_RE = re.compile(r"[①-⑨]")
SUMMARY_BLOCK_RE = re.compile(r"^①.*\n\s*②.*\n\s*③", re.M)
LIST_NO_RE = re.compile(r"^\s*(?:#{2,3}\s*)?(?:▍\s*)?\d{1,2}\.\s+")  # "▍1. ", "2. ": numbering, not a fact
SUMMARY_LINE_RE = re.compile(r"^[①-⑨]\s*[^:：]{1,20}[:：]\s+\S")
NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")
# 2027-01-01: two of three lines saying the intro again made the box useless. Measured on 12 summaries:
# repeating lines share 0.66 or more of their words with the intro, useful ones mostly under 0.6.
SUMMARY_REPEAT_SHARE = 0.6
SUMMARY_REPEAT_MAX = 1  # one line may restate the answer
WORD_RE = re.compile(r"[가-힣]{2,}|[A-Za-z]+|\d[\d.,]*")
# style-guide 1-7: sentences that pass on what a source said ("한국 안내는 ~라고 적는다"). Posts of
# 2026-12-26~31 mostly run 6~23%; the one that read like a relay was 32%. "발표한다" is left out: schedules use it.
VOICE_SHARE_MAX = 0.25
VOICE_SENTENCES_MIN = 10  # a share of fewer sentences says nothing
REPORTED_RE = re.compile(
    r"(?:안내|설명|평가|보도|지적|주장|분석|전망|추정|집계|소개|강조)(?:했다|한다|됐다|된다|하며|하고)"
    r"|(?:적었|적는|밝혔|전했|말했|권했|알린|적고 있|적혀 있|쓰여 있|안내돼 있|안내되어 있)다(?=[.\s]|$)"
    r"|고 (?:쓴|썼|봤)다(?=[.\s]|$)|에 따르면")  # "계속 쓴다"(use) is not reported speech
NOT_PROSE_RE = re.compile(r"^\s*(?:\||※|\[|[①-⑨]|\*사진|#|▍|문제 소지)")

SOURCES_RE = re.compile(r"^\W*(?:#+\s*)?(?:\*\*)?참고 출처")
SOURCE_ITEM_RE = re.compile(r"^\s*[-*]\s+\S")
LINK_RE = re.compile(r"\[[^\]]+\]\(https?://[^)\s]+\)")
IMAGE_RE = re.compile(r"^\s*(?:!\[.*?\]\(.*?\)|\[IMAGE\s*:.*\])\s*$")
COVER_RE = re.compile(r"thumbnail\.png|대표 이미지")
SECTION_RE = re.compile(r"^(?:#{2,3}\s|▍)")
BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
HL_RE = re.compile(r"==(.+?)==")
HASHTAG_COUNT = 10
LATIN_RE = re.compile(r"[A-Za-z][A-Za-z0-9]*")
MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\([^)]*\)")
URL_RE = re.compile(r"https?://\S+")
ACRONYM_RE = re.compile(r"[A-Z]{2,}(?![a-z])")  # IRP, KRX, the GPT in ChatGPT; not the C of Chat
ACRONYM_MAX = 5
HASHTAG_LINE_RE = re.compile(r"^#[^\s#]+(?:\s+#[^\s#]+)*\s*$")
# Relative dates change meaning after publishing. "내일배움카드" is a programme name.
RELATIVE_DATE_RE = re.compile(
    r"(?<![가-힣])(?:오늘|어제|그저께|그제|내일(?!배움)|모레|금주|올해|작년|내년|지난해"
    r"|(?:이번|지난|다음)\s?(?:주|달)|지난\s\d{1,2}일)")

# style-guide 1-6 (2026-12-19): write only what was confirmed; drop "not confirmed" sentences.
UNCONFIRMED_RE = re.compile(
    r"확인(?:되지|하지)\s?(?:않|못)|확인할\s?수\s?없|공개(?:되지|하지)\s?않았|밝히지\s?않았"
    r"|나와\s?있지\s?않|알려지지\s?않았")


def body_lines(text: str) -> list[str]:
    lines = text.splitlines()
    start = next((i + 1 for i, line in enumerate(lines) if line.startswith("# ")), 0)
    body = []
    for line in lines[start:]:
        if SOURCES_RE.match(line):
            break
        if not IMAGE_RE.match(line):
            body.append(line)
    return body


def image_count(text: str) -> int:
    """Count body image lines (![..](..) or [IMAGE : ..]) between the title and 참고 출처."""
    lines = text.splitlines()
    start = next((i + 1 for i, line in enumerate(lines) if line.startswith("# ")), 0)
    count = 0
    for line in lines[start:]:
        if SOURCES_RE.match(line):
            break
        if IMAGE_RE.match(line):
            count += 1
    return count


def title_line(text: str) -> str:
    return next((line[2:] for line in text.splitlines() if line.startswith("# ")), "")


def plain_text(lines: list[str]) -> str:
    return HL_RE.sub(r"\1", BOLD_RE.sub(r"\1", "\n".join(lines)))


def hashtags(text: str) -> list[str]:
    """Words of the last hashtag line ("#a #b ..."), without the '#'."""
    tag_lines = [line for line in text.splitlines() if HASHTAG_LINE_RE.match(line.strip())]
    return [t.lstrip("#") for t in tag_lines[-1].split()] if tag_lines else []


def squash(text: str) -> str:
    """Lowercase and drop spaces and joiners, so "GMR-001" matches #GMR001."""
    return re.sub(r"[\s\-·.,/]", "", text).lower()


def tag_in_text(tag: str, squashed: str) -> bool:
    """A tag counts if it is in the text, or is two body words joined (#비트코인전망)."""
    if tag in squashed:
        return True
    return any(tag[:i] in squashed and tag[i:] in squashed for i in range(2, len(tag) - 1))


def hashtag_problems(text: str) -> list[str]:
    tags = hashtags(text)
    if len(tags) != HASHTAG_COUNT:
        return [f"해시태그 {len(tags)}개 (기준 {HASHTAG_COUNT}개, 마지막 줄에 #단어 형식)"]
    squashed = squash(plain_text([title_line(text)] + body_lines(text)))
    missing = [t for t in tags if not tag_in_text(squash(t), squashed)]
    if missing:
        return [f"본문에 없는 해시태그 {len(missing)}개: {', '.join(missing)}"]
    return []


def relative_date_problems(text: str) -> list[str]:
    found = RELATIVE_DATE_RE.findall(plain_text([title_line(text)] + body_lines(text)))
    if not found:
        return []
    shown = ", ".join(f"'{w}'" for w in dict.fromkeys(found))
    return [f"상대 날짜 {len(found)}개: {shown} (절대 날짜로 쓴다)"]


def keyword_re(word: str) -> re.Pattern:
    """Match a keyword ignoring case and spaces ("PS 포탈" = "ps포탈")."""
    chars = [re.escape(c) for c in word if not c.isspace()]
    return re.compile(r"\s*".join(chars), re.IGNORECASE)


def in_suggestions(word: str, suggestions: list[str]) -> bool:
    return any(squash(word) in squash(s) for s in suggestions)


def keyword_format_problems(keywords: dict) -> list[str]:
    main = keywords.get("main")
    subs = keywords.get("subs")
    problems = []
    if not isinstance(main, str) or not main.strip():
        problems.append("keywords.json에 메인 키워드(main)가 없다")
    if (not isinstance(subs, list) or not SUBS_MIN <= len(subs) <= SUBS_MAX
            or not all(isinstance(s, str) and s.strip() for s in subs)):
        problems.append(f"keywords.json의 서브 키워드(subs)는 {SUBS_MIN}~{SUBS_MAX}개다")
    return problems


def suggestion_problems(keywords: dict) -> tuple[list[str], list[str]]:
    """Main and sub keywords must come from autocomplete when it returned anything."""
    found = [s for per_query in (keywords.get("suggest") or {}).values() if isinstance(per_query, dict)
             for source in per_query.values() if isinstance(source, list) for s in source]
    if not found:
        return [], ["자동완성 결과가 없어 키워드 출처 검사를 건너뛰었다"]
    words = [keywords["main"]] + keywords["subs"]
    missing = [w for w in words if not in_suggestions(w, found)]
    if missing:
        return [f"자동완성에 없는 키워드: {', '.join(missing)} (독자가 치는 말로 고른다)"], []
    return [], []


def placement_problems(text: str, main: str, subs: list[str]) -> list[str]:
    title = title_line(text)
    body = body_lines(text)
    main_re = keyword_re(main)
    problems = []
    hit = main_re.search(title)
    if not hit or len(re.sub(r"\s", "", title[:hit.start()])) > TITLE_KEYWORD_POS:
        problems.append(f"제목 앞 {TITLE_KEYWORD_POS}자 안에 메인 키워드 '{main}'가 없다 (표기 그대로 맨 앞에)")
    elif len(main_re.findall(title)) > 1:
        problems.append(f"제목에서 메인 키워드 '{main}' 반복")
    first_head = next((i for i, line in enumerate(body) if SECTION_RE.match(line)), len(body))
    intro = [line for line in body[:first_head] if not CIRCLED_LINE_RE.match(line)]
    if not main_re.search(plain_text(intro)):
        problems.append(f"도입(첫 소제목 앞)에 메인 키워드 '{main}'가 없다")
    uses = len(main_re.findall(plain_text(body)))
    if not KEYWORD_USES_MIN <= uses <= KEYWORD_USES_MAX:
        problems.append(f"본문 메인 키워드 '{main}' {uses}회 (기준 {KEYWORD_USES_MIN}~{KEYWORD_USES_MAX}회)")
    unused = [s for s in subs if not keyword_re(s).search(plain_text(body))]
    if unused:
        problems.append(f"본문에 없는 서브 키워드: {', '.join(unused)}")
    heads = [line for line in body if SECTION_RE.match(line)]
    if not any(keyword_re(w).search(h) for w in [main] + subs for h in heads):
        problems.append("메인·서브 키워드가 들어간 소제목이 하나도 없다")
    return problems


def term_list_problems(keywords: dict, key: str) -> list[str]:
    value = keywords.get(key)
    if value is None or (isinstance(value, list) and all(isinstance(w, str) and w.strip() for w in value)):
        return []
    return [f"keywords.json의 {key}는 단어 목록이다"]


def related_format_problems(keywords: dict) -> list[str]:
    value = keywords.get("related")
    if value is None:
        return []
    ok = isinstance(value, list) and all(
        isinstance(r, dict) and str(r.get("url", "")).startswith("https://") and r.get("title") for r in value)
    if not ok:
        return ["keywords.json의 related는 {title, url} 목록이다"]
    if len(value) > RELATED_MAX:
        return [f"관련 글 {len(value)}개 (최대 {RELATED_MAX}개)"]
    return []


def intel_problems(text: str, keywords: dict) -> list[str]:
    """seo-guide 4-4: AI 브리핑 words, top-blog common words and earlier-post links must be in the draft."""
    problems = (term_list_problems(keywords, "common") + term_list_problems(keywords, "brief")
                + related_format_problems(keywords))
    if problems:
        return problems
    body = body_lines(text)
    plain = plain_text([title_line(text)] + body)
    heads = plain_text([line for line in body if SECTION_RE.match(line)])
    missing = [w for w in keywords.get("common") or [] if not keyword_re(w).search(plain)]
    if missing:
        problems.append(f"본문에 없는 상위 글 공통어: {', '.join(missing)}")
    brief = keywords.get("brief") or []
    absent = [w for w in brief if not keyword_re(w).search(plain)]
    if absent:
        problems.append(f"본문에 없는 AI 브리핑 단어: {', '.join(absent)}")
    elif brief and not any(keyword_re(w).search(heads) for w in brief):
        problems.append("AI 브리핑 단어가 들어간 소제목이 하나도 없다")
    body_text = "\n".join(body)
    lost = [r["url"] for r in keywords.get("related") or [] if f"]({r['url']})" not in body_text]
    if lost:
        problems.append(f"본문에 없는 관련 글 링크: {', '.join(lost)} (지난 글 링크 줄, style-guide 8-4-1)")
    return problems


def has_table(body: list[str]) -> bool:
    return any(re.match(r"^\s*\|[\s:|-]+\|\s*$", line) for line in body)


def form_problems(text: str, keywords: dict) -> list[str]:
    """The part every form cannot do without (style-guide 6-3)."""
    form = keywords.get("form")
    if form is None:
        return []
    if form not in FORMS:
        return [f"keywords.json의 form '{form}'은 없는 글 틀이다 ({'·'.join(FORMS)})"]
    body = body_lines(text)
    plain = plain_text(body)
    unlinked = re.sub(r"\[[^\]]*\]\([^)]*\)|https?://\S+", "", "\n".join(body)).replace("==", "")
    steps = sum(1 for line in body if re.match(r"^\s*\d{1,2}\.\s+\S", line))
    questions = sum(1 for line in body if SECTION_RE.match(line) and "?" in line)
    dates = len(re.findall(r"\d{1,2}월\s?\d{1,2}일", plain))
    missing = {
        "비교형": None if has_table(body) else "비교 표가 없다",
        "따라 하기형": None if steps >= 3 else f"번호 단계 {steps}개 (기준 3개 이상)",
        "계산형": None if re.search(r"\d[^\n=×÷]{0,20}[×÷=]\s*\(?[\d,]", unlinked) else "계산 과정(× ÷ = 이 든 식)이 없다",
        "일정형": None if has_table(body) and dates >= 2 else "날짜가 든 일정 표가 없다",
        "질문답형": None if questions >= 2 else f"물음표 소제목 {questions}개 (기준 2개 이상)",
    }[form]
    return [f"{form}인데 {missing} (style-guide 6-3)"] if missing else []


def number_set(text: str) -> set[str]:
    """Numbers in one form, so 09:00 = 9시, 3.50% = 3.5% and 01-05 = 1월 5일."""
    found = NUMBER_RE.findall(re.sub(r"(\d):00(?!\d)", r"\1", text).replace(",", ""))
    return {(n.rstrip("0").rstrip(".") if "." in n else n).lstrip("0") or "0" for n in found}


def word_stems(text: str) -> set[str]:
    """Words without most Korean endings: the first two syllables ("구독이", "구독은" -> "구독")."""
    return {w[:2] if "가" <= w[0] <= "힣" else w.lower().rstrip(".,") for w in WORD_RE.findall(text)}


def repeats(line: str, intro: str) -> bool:
    """Mostly the intro's words, unless at least half of the line's numbers are new (another deadline, another price)."""
    words, figures = word_stems(line), number_set(line)
    if figures and len(figures - number_set(intro)) * 2 >= len(figures):
        return False
    return bool(words) and len(words & word_stems(intro)) / len(words) >= SUMMARY_REPEAT_SHARE


def summary_problems(text: str) -> list[str]:
    """style-guide 5-1: exactly ① ② ③ between the intro and the first heading, each "이름: 내용", and no
    number the rest of the post leaves unexplained. build_upload turns every line that starts with a
    circled number into the summary box, so none may stand elsewhere."""
    body = body_lines(text)
    first_head = next((i for i, line in enumerate(body) if SECTION_RE.match(line)), len(body))
    lines = [line.strip() for line in body[:first_head] if CIRCLED_LINE_RE.match(line)]
    if "".join(line[0] for line in lines) != SUMMARY_MARKS:
        return [f"도입 아래 3줄 요약(①②③)이 {len(lines)}줄이다 (첫 소제목 앞에 ①②③ 한 줄씩, 들여쓰기 없이. style-guide 5-1)"]
    problems = []
    if not SUMMARY_BLOCK_RE.search(text):
        problems.append("요약 ①②③ 사이에 이미지나 다른 글이 있다 (세 줄을 붙여 쓴다)")
    stray = [line for line in body[first_head:] if CIRCLED_LINE_RE.match(line)]
    if stray:
        problems.append(f"요약 밖에서 ①로 시작하는 줄 {len(stray)}개 (본문 목록은 '1. ' 형식으로 쓴다)")
    plain = [line for line in lines if not SUMMARY_LINE_RE.match(line)]
    if plain:
        problems.append(f"이름이 없는 요약 줄 {len(plain)}개 ('① 이름: 내용' 형식)")
    long = [line for line in lines if len(line) > SUMMARY_LINE_MAX]
    if long:
        problems.append(f"{SUMMARY_LINE_MAX}자 넘는 요약 줄 {len(long)}개")
    intro = plain_text([line for line in body[:first_head] if not CIRCLED_LINE_RE.match(line)])
    repeated = [line for line in lines if repeats(line, intro)]
    if len(repeated) > SUMMARY_REPEAT_MAX:
        problems.append(f"도입을 되풀이하는 요약 줄 {len(repeated)}개: {' / '.join(line[:24] for line in repeated)} "
                        f"({SUMMARY_REPEAT_MAX}개까지. 도입에 없는 숫자·기한·예외로 바꾼다)")
    rest = "\n".join(LIST_NO_RE.sub("", line) for line in body if line.strip() not in lines)
    lost = sorted(number_set(" ".join(lines)) - number_set(rest))
    if lost:
        problems.append(f"요약에만 있고 본문에 없는 숫자: {', '.join(lost)} (본문과 같은 표기로 쓴다)")
    return problems


def own_check_problems(keywords: dict) -> list[str]:
    """`own_check`: what the user can capture before posting. Shown in the upload file's info box only."""
    value = keywords.get("own_check")
    if value is None:
        return []
    ok = isinstance(value, list) and len(value) <= OWN_CHECK_MAX and all(
        isinstance(v, dict) and v.get("what") and v.get("where") for v in value)
    return [] if ok else [f"keywords.json의 own_check는 {{what, where}} 목록이고 {OWN_CHECK_MAX}개 이하다"]


def keyword_problems(text: str, keywords: dict) -> tuple[list[str], list[str]]:
    """seo-guide 2-2·4-2: keyword map from keywords.json, checked against title and body."""
    problems = keyword_format_problems(keywords)
    if problems:
        return problems, []
    problems, notes = suggestion_problems(keywords)
    problems += placement_problems(text, keywords["main"], keywords["subs"])
    problems += summary_problems(text) + form_problems(text, keywords) + own_check_problems(keywords)
    return problems + intel_problems(text, keywords), notes


def load_keywords(draft: Path) -> tuple[dict | None, list[str]]:
    """Read keywords.json next to the draft (written at CLAUDE.md "검색어 확인")."""
    path = draft.parent / "keywords.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None, [f"keywords.json 없음 ({path.parent.name}, CLAUDE.md 검색어 확인 단계에서 만든다)"]
    except (OSError, ValueError) as exc:
        return None, [f"keywords.json을 읽지 못했다: {exc}"]
    if not isinstance(data, dict):
        return None, ["keywords.json은 객체여야 한다"]
    return data, []


def source_items(text: str) -> list[str] | None:
    """Return the list items under "참고 출처", or None if the section is missing."""
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if SOURCES_RE.match(line)), None)
    if start is None:
        return None
    return [line for line in lines[start + 1:] if SOURCE_ITEM_RE.match(line)]


def source_problems(text: str) -> list[str]:
    items = source_items(text)
    if items is None or not items:
        return ["참고 출처 목록이 없다"]
    unlinked = [line for line in items if not LINK_RE.search(line)]
    if unlinked:
        return [f"원문 링크 없는 참고 출처 {len(unlinked)}개 ([자료명](https://...) 형식)"]
    return []


def unconfirmed_problems(text: str) -> list[str]:
    body = plain_text([title_line(text)] + body_lines(text))
    sentences = [part.strip() for part in re.split(r"(?<=[.?!])\s+|\n", body) if UNCONFIRMED_RE.search(part)]
    if not sentences:
        return []
    shown = " / ".join(sentence[:40] for sentence in sentences[:3])
    return [f"미확인 문장 {len(sentences)}개: {shown} (확인한 내용만 쓰고 이 문장은 뺀다)"]


def prose_sentences(text: str) -> list[str]:
    """Sentences of the running text, without tables, headings, links, the summary and closing notes."""
    lines = [line for line in body_lines(text) if not NOT_PROSE_RE.match(line)]
    return [s.strip() for s in re.split(r"(?<=[가-힣]\.)\s+|\n", plain_text(lines)) if s.strip()]


def voice_problems(text: str) -> list[str]:
    """style-guide 1-7: the writer explains; a source is named only for opinions and unofficial single-source facts."""
    sentences = prose_sentences(text)
    told = [s for s in sentences if REPORTED_RE.search(s)]
    if len(sentences) < VOICE_SENTENCES_MIN or len(told) / len(sentences) <= VOICE_SHARE_MAX:
        return []
    shown = " / ".join(s[:30] for s in told[:3])
    return [f"남의 말을 전달하는 문장 {len(told)}/{len(sentences)}개 (기준 {VOICE_SHARE_MAX:.0%} 이하): {shown} "
            "(공식 자료의 사실은 주체 없이 글쓴이 문장으로 쓴다. 의견의 주체는 지우지 않는다, style-guide 1-3·1-7)"]


def cover_problems(text: str) -> list[str]:
    """The cover is added by the upload file (Tistory) or by hand (Naver); in the body it would show twice."""
    found = [line for line in text.splitlines() if IMAGE_RE.match(line) and COVER_RE.search(line)]
    return [f"본문에 대표 이미지 줄 {len(found)}개 (본문에는 본문 이미지만 둔다. 줄을 빼거나 설명을 본문 이미지 내용으로 바꾼다)"] if found else []


def latin_words(text: str) -> list[str]:
    """Latin-letter words of 2+ chars, leaving out markdown links and bare URLs (copied titles/addresses)."""
    return [w for w in LATIN_RE.findall(URL_RE.sub(" ", MD_LINK_RE.sub(" ", text))) if len(w) >= 2]


def case_problems(text: str, reference: str = "") -> list[str]:
    """style-guide 1-8 (2026-12-27): acronyms in capitals. Autocomplete returns "irp"·"krx"·"챗gpt";
    when the post or research.md writes the same letters in capitals (IRP, KRX, the GPT of ChatGPT),
    the lowercase form is flagged. Ordinary words (projects, pre) are left alone."""
    own = latin_words("\n".join([title_line(text)] + body_lines(text)))
    caps = set(ACRONYM_RE.findall(" ".join(own + latin_words(reference))))
    fixes = sorted({w for w in own if w.islower() and len(w) <= ACRONYM_MAX and w.upper() in caps})
    if not fixes:
        return []
    shown = ", ".join(f"{w}→{w.upper()}" for w in fixes)
    return [f"영문 약어 소문자: {shown} (공식 표기 대문자로. 키워드도 같은 표기, style-guide 1-8)"]


def stats(text: str, keywords: dict | None = None, reference: str = "") -> dict:
    """Measure a draft. Keyword rules run only when a keyword map is given.
    `reference` is research.md, used to learn the standard case of English terms."""
    body = body_lines(text)
    plain = [line for line in body if not SECTION_RE.match(line)]
    bolds = [m for line in plain for m in BOLD_RE.findall(line)]
    highlights = [m for line in plain for m in HL_RE.findall(line)]
    chars = len(re.sub(r"\s", "", HL_RE.sub(r"\1", BOLD_RE.sub(r"\1", "\n".join(body)))))
    sections = sum(1 for line in body if SECTION_RE.match(line))
    problems = []
    notes = []
    if chars > BODY_MAX:
        problems.append(f"본문 {chars}자 (기준 {BODY_MAX}자 이하)")
    elif chars < BODY_MIN:
        problems.append(f"본문 {chars}자 (기준 {BODY_MIN}자 이상, research.md 내용으로 보충)")
    if len(bolds) > BOLD_MAX:
        problems.append(f"굵게 {len(bolds)}개 (기준 {BOLD_MAX}개 이하)")
    long_bolds = [b for b in bolds if len(b) > BOLD_SPAN_MAX]
    if long_bolds:
        problems.append(f"30자 넘는 굵게 {len(long_bolds)}개")
    if len(highlights) > HL_MAX:
        problems.append(f"형광펜 {len(highlights)}개 (기준 {HL_MAX}개 이하)")
    long_hl = [h for h in highlights if len(h) > HL_SPAN_MAX]
    if long_hl:
        problems.append(f"형광펜 {HL_SPAN_MAX}자 넘는 문장 {len(long_hl)}개")
    if not SECTIONS_MIN <= sections <= SECTIONS_MAX:
        problems.append(f"소제목 {sections}개 (기준 {SECTIONS_MIN}~{SECTIONS_MAX}개)")
    images = image_count(text)
    if images > IMAGES_MAX:
        problems.append(f"본문 이미지 {images}장 (기준 {IMAGES_MAX}장 이하)")
    problems += source_problems(text)
    problems += hashtag_problems(text)
    problems += relative_date_problems(text)
    problems += unconfirmed_problems(text)
    problems += case_problems(text, reference)
    problems += voice_problems(text) + cover_problems(text)
    if keywords is not None:
        kw_problems, kw_notes = keyword_problems(text, keywords)
        problems += kw_problems
        notes += kw_notes
    return {"images": images, "hashtags": len(hashtags(text)), "body_chars": chars, "bold_count": len(bolds), "highlight_count": len(highlights), "sections": sections,
            "ok": not problems, "problems": problems, "notes": notes}


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: python tools/post_stats.py <draft.md>", file=sys.stderr)
        return 2
    path = Path(sys.argv[1])
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"cannot read {path}: {exc}", file=sys.stderr)
        return 2
    keywords, load_problems = load_keywords(path)
    if keywords is not None and not keywords.get("form"):
        load_problems = load_problems + [f"keywords.json에 글 틀(form)이 없다 ({'·'.join(FORMS)}, style-guide 6-3)"]
    research = path.parent / "research.md"
    reference = research.read_text(encoding="utf-8", errors="replace") if research.exists() else ""
    result = stats(text, keywords, reference)
    if load_problems:
        result = {**result, "ok": False, "problems": result["problems"] + load_problems}
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
