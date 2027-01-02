"""Find things that touch or cover each other in a blog image (2027-01-02, user request: "겹치는 부분 없이 깔끔하게").

check_images.py runs COLLECT_LAYOUT_JS in the page and passes the result to overlap_problems().
The page reports three lists in page pixels:
  texts  one entry per text line, with `box`: the nearest painted ancestor (card, bar, chip) or None
  lines  thin visible strokes: borders, thin elements, ::before/::after, SVG lines. Parts hidden
         behind something opaque are left out, so a line passing behind a card is fine.
  boxes  filled areas: cards, bars
  photos pictures; nothing is written on them in a body image
  strokes points along slanted and curved SVG lines
  covered text lines hidden under something opaque
Not seen: lines moved with CSS transform on ::before/::after.
"""

LINE_GAP_X = 8  # px between a vertical line and the text beside it
LINE_GAP_Y = 4
TEXT_TRIM = 0.18  # share of a text line's height that is empty above and below the letters
SLACK = 2
CROSS_MIN = 12  # a line must run over a box, and past it, by this much (the page samples every 6px)
DOT_MAX = 72  # number circles and timeline dots sit on their line on purpose
MAX_MESSAGES = 8

COLLECT_LAYOUT_JS = r"""
() => {
  const THIN = 8, LONG = 40, STEP = 6;
  const W = document.documentElement.clientWidth, H = document.documentElement.clientHeight;
  const alpha = c => {
    if (!c || c === 'none' || c === 'transparent') return 0;
    const m = /^rgba\((?:[^,]+,){3}([^)]+)\)/.exec(c) || /\/\s*([\d.]+)\s*\)/.exec(c);
    return m ? parseFloat(m[1]) : 1;
  };
  const rect = (l, t, r, b) => ({left: l, top: t, right: r, bottom: b});
  const shown = el => el.checkVisibility({opacityProperty: true, visibilityProperty: true});
  const filled = s => alpha(s.backgroundColor) > 0.05 || s.backgroundImage !== 'none';
  const solidGradient = image => /gradient\(/.test(image) && (image.match(/rgba\([^)]+\)/g) || []).every(c => alpha(c) > 0.95);
  const opaque = el => { const s = getComputedStyle(el);
    if (+s.opacity <= 0.95) return false;
    if (el instanceof SVGElement) return el instanceof SVGGeometryElement && alpha(s.fill) > 0.95;
    return alpha(s.backgroundColor) > 0.95 || /url\(/.test(s.backgroundImage) || solidGradient(s.backgroundImage) || el.tagName === 'IMG'; };
  const hidden = (el, x, y) => { const stack = document.elementsFromPoint(x, y), at = stack.indexOf(el);
    return at > 0 && stack.slice(0, at).some(e => !el.contains(e) && opaque(e)); };
  const px = (v, size) => v.endsWith('%') ? parseFloat(v) / 100 * size : parseFloat(v) || 0;
  // circles are number badges, dots or background decoration, not bars or cards
  const circle = (r, s) => Math.abs(r.width - r.height) < 2 && px(s.borderTopLeftRadius, r.width) >= r.width * .45;
  const texts = [], lines = [], boxes = [], photos = [], strokes = [], covered = [];

  // keep only the stretches of a line that nothing opaque covers
  const addLine = (el, r) => {
    const upright = r.bottom - r.top > r.right - r.left;
    const from = upright ? r.top : r.left, to = upright ? r.bottom : r.right;
    if (to - from < LONG || Math.min(r.right - r.left, r.bottom - r.top) > THIN) return;
    let start = null;
    const flush = end => { if (start !== null && end - start >= STEP)
      lines.push(upright ? rect(r.left, start, r.right, end) : rect(start, r.top, end, r.bottom)); start = null; };
    for (let p = from; p < to; p += STEP) {
      const mid = upright ? (r.left + r.right) / 2 : (r.top + r.bottom) / 2;
      const stack = upright ? document.elementsFromPoint(mid, p) : document.elementsFromPoint(p, mid);
      const at = stack.indexOf(el);  // a card's own children also hide its border
      if (at > 0 && stack.slice(0, at).some(opaque)) flush(p); else if (start === null) start = p;
    }
    flush(to);
  };

  // slanted and curved SVG strokes, as the points they pass through
  const addStroke = el => {
    const length = el.getTotalLength(), at = el.getScreenCTM();
    if (length < LONG || !at) return;
    for (let d = 0; d <= length; d += Math.max(STEP, length / 600)) {
      const p = el.getPointAtLength(d).matrixTransform(at);
      if (!hidden(el, p.x, p.y)) strokes.push(rect(p.x, p.y, p.x, p.y));
    }
  };

  const pseudoLine = (el, r, which) => {
    const s = getComputedStyle(el, which), host = getComputedStyle(el);
    if (s.content === 'none' || s.position !== 'absolute' || host.position === 'static' || !filled(s)) return;
    const l = r.left + parseFloat(host.borderLeftWidth) + parseFloat(s.left) + parseFloat(s.marginLeft);
    const t = r.top + parseFloat(host.borderTopWidth) + parseFloat(s.top) + parseFloat(s.marginTop);
    const box = rect(l, t, l + parseFloat(s.width), t + parseFloat(s.height));
    if (Object.values(box).every(Number.isFinite)) addLine(el, box);
  };

  for (const el of document.body.querySelectorAll('*')) {
    if (!shown(el)) continue;
    const s = getComputedStyle(el), r = el.getBoundingClientRect();
    if (el instanceof SVGElement) {
      if (!(el instanceof SVGGeometryElement)) continue;
      const half = alpha(s.stroke) > 0.05 ? (parseFloat(s.strokeWidth) || 0) / 2 : 0;
      const padX = r.width < THIN ? half : 0, padY = r.height < THIN ? half : 0;
      if (half || alpha(s.fill) > 0.05) addLine(el, rect(r.left - padX, r.top - padY, r.right + padX, r.bottom + padY));
      if (half && Math.min(r.width, r.height) > THIN) addStroke(el);
      if (el.tagName === 'rect' && alpha(s.fill) > 0.05 && Math.min(r.width, r.height) > THIN && !(r.width > W * .95 && r.height > H * .95))
        boxes.push(rect(r.left, r.top, r.right, r.bottom));
      continue;
    }
    if ((el.tagName === 'IMG' || /url\(/.test(s.backgroundImage)) && Math.min(r.width, r.height) > 200)
      photos.push(rect(r.left, r.top, r.right, r.bottom));
    if (filled(s)) {
      if (Math.min(r.width, r.height) <= THIN) addLine(el, rect(r.left, r.top, r.right, r.bottom));
      else if (!(r.width > W * .95 && r.height > H * .95) && !circle(r, s)) boxes.push(rect(r.left, r.top, r.right, r.bottom));
    }
    pseudoLine(el, r, '::before');
    pseudoLine(el, r, '::after');
    const round = Math.min(px(s.borderTopLeftRadius, r.height), r.height / 2, r.width / 2);
    const side = name => { const w = parseFloat(s[`border${name}Width`]);
      return w && !['none', 'hidden'].includes(s[`border${name}Style`]) && alpha(s[`border${name}Color`]) > 0.05 ? w : 0; };
    let w;
    if ((w = side('Left'))) addLine(el, rect(r.left, r.top + round, r.left + w, r.bottom - round));
    if ((w = side('Right'))) addLine(el, rect(r.right - w, r.top + round, r.right, r.bottom - round));
    if ((w = side('Top'))) addLine(el, rect(r.left + round, r.top, r.right - round, r.top + w));
    if ((w = side('Bottom'))) addLine(el, rect(r.left + round, r.bottom - w, r.right - round, r.bottom));
  }

  const owner = el => {
    for (let e = el; e && e !== document.body; e = e.parentElement) {
      if (e instanceof SVGElement) continue;
      const r = e.getBoundingClientRect();
      if (filled(getComputedStyle(e)) && !(r.width > W * .95 && r.height > H * .95)) return rect(r.left, r.top, r.right, r.bottom);
    }
    return null;
  };
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode, el = node.parentElement;
    if (!node.textContent.trim() || ['STYLE', 'SCRIPT'].includes(el.tagName) || !shown(el)) continue;
    const range = document.createRange();
    range.selectNodeContents(node);
    for (const r of range.getClientRects())
      if (r.width && r.height) {
        const label = node.textContent.trim().slice(0, 20);
        if (hidden(el, (r.left + r.right) / 2, (r.top + r.bottom) / 2)) covered.push(label);
        else texts.push({label, box: owner(el), ...rect(r.left, r.top, r.right, r.bottom)});
      }
  }
  return {texts, lines, boxes, photos, strokes, covered};
}
"""


def _letters(text: dict) -> dict:
    """The text line without the empty space above and below its letters."""
    trim = (text["bottom"] - text["top"]) * TEXT_TRIM
    return {**text, "top": text["top"] + trim, "bottom": text["bottom"] - trim}


def _shared(a: dict, b: dict) -> tuple[float, float]:
    """Shared width and height; negative values are the gap between the two."""
    return (min(a["right"], b["right"]) - max(a["left"], b["left"]),
            min(a["bottom"], b["bottom"]) - max(a["top"], b["top"]))


def _inside(inner: dict, outer: dict) -> bool:
    return (inner["left"] >= outer["left"] - SLACK and inner["right"] <= outer["right"] + SLACK
            and inner["top"] >= outer["top"] - SLACK and inner["bottom"] <= outer["bottom"] + SLACK)


def _inside_strictly(point: dict, text: dict) -> bool:
    return text["left"] < point["left"] < text["right"] and text["top"] < point["top"] < text["bottom"]


def _upright(line: dict) -> bool:
    return line["bottom"] - line["top"] > line["right"] - line["left"]


def _line_touches(line: dict, text: dict) -> bool:
    across, down = _shared(line, text)
    return (down > SLACK and across > -LINE_GAP_X) if _upright(line) else (across > SLACK and down > -LINE_GAP_Y)


def _line_crosses(line: dict, box: dict) -> bool:
    """The line lies on the box and runs on past it: an axis over a bar, not a divider inside a card."""
    if max(box["right"] - box["left"], box["bottom"] - box["top"]) <= DOT_MAX:
        return False
    across, down = _shared(line, box)
    if _upright(line):
        past = max(box["top"] - line["top"], line["bottom"] - box["bottom"])
        return across > 1 and down > CROSS_MIN and past > CROSS_MIN
    past = max(box["left"] - line["left"], line["right"] - box["right"])
    return down > 1 and across > CROSS_MIN and past > CROSS_MIN


def _rect(item: dict) -> tuple[float, ...]:
    return tuple(item[side] for side in ("left", "top", "right", "bottom"))


def _text_problems(text: dict, others: list[dict], boxes: list[dict]) -> list[str]:
    label, own, problems = text["label"], text.get("box"), []
    if own and not _inside(text, own):
        problems.append(f"글자가 상자 밖으로 나갔다: '{label}' (상자를 키우거나 글자를 줄인다)")
    for other in others:
        across, down = _shared(text, other)
        if across > SLACK and down > SLACK:
            problems.append(f"글자끼리 겹친다: '{label}' · '{other['label']}'")
    for box in boxes:
        across, down = _shared(text, box)
        if across > SLACK + 1 and down > SLACK + 1 and not _inside(text, box) and not (own and _rect(own) == _rect(box)):
            problems.append(f"글자가 막대·상자 끝에 걸쳤다: '{label}' (안이나 밖 한쪽에만 둔다)")
    return problems


def photo_problems(layout: dict) -> list[str]:
    """Words on a photo hide the subject and are hard to read: tag and title go below it."""
    labels = [t["label"] for t in map(_letters, layout["texts"])
              if any(min(_shared(t, photo)) > SLACK for photo in layout.get("photos", []))]
    return [f"사진 위에 글자가 있다: {' / '.join(dict.fromkeys(labels))} (태그·제목을 사진 아래로 옮긴다)"] if labels else []


def overlap_problems(layout: dict) -> list[str]:
    texts = [_letters(t) for t in layout["texts"]]
    lines, boxes = layout["lines"], layout["boxes"]
    problems = [f"선이 글자에 붙거나 겹친다: '{t['label']}' (선을 지우거나 글자와 {LINE_GAP_X}px 넘게 띄운다)"
                for t in texts if any(_line_touches(line, t) for line in lines)]
    problems += [f"선이 막대·상자 위를 지나간다 (x {line['left']:.0f}, y {line['top']:.0f}): 선을 지우거나 막대 뒤·밖에 둔다"
                 for line in lines if any(_line_crosses(line, box) for box in boxes)]
    problems += [f"선이 글자 위를 지나간다: '{t['label']}' (글자를 선에서 떼거나 글자 뒤에 흰 바탕을 깐다)"
                 for t in texts if any(_inside_strictly(point, t) for point in layout.get("strokes", []))]
    problems += [f"글자가 다른 것에 가려졌다: '{label}'" for label in layout.get("covered", [])]
    for i, text in enumerate(texts):
        problems += _text_problems(text, texts[i + 1:], boxes)
    return list(dict.fromkeys(problems))[:MAX_MESSAGES]
