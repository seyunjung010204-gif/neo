"""lcoffice — 로컬 모델용 문서 생성 툴킷 (한글 지원, 오프라인).

로컬 모델은 '내용(스펙/마크다운)'만 만들고, 디자인·서식은 이 모듈이 책임진다.

    from lcoffice import make_pptx, make_pdf, make_docx, make_xlsx, make_chart

make_pptx(spec, "발표.pptx")          # 슬라이드 스펙(dict) -> 16:9 PPT (14가지 레이아웃, 글자 자동 맞춤)
make_pdf(markdown, "보고서.pdf")       # 마크다운 -> PDF (한글 폰트 내장)
make_docx(markdown, "보고서.docx")     # 마크다운 -> Word
make_xlsx({"시트": [[헤더..],[행..]]}, "표.xlsx")
make_chart({...}, "chart.png")        # matplotlib 차트 이미지 (PPT/PDF에 넣기 좋음)
check_pptx("발표.pptx"), check_pdf("보고서.pdf")  # 결과물 자동 점검
"""
import os, re

FONT_KO = "Apple SD Gothic Neo"
_TTF_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/AppleGothic.ttf",
    "/Library/Fonts/NanumGothic.ttf",
    os.path.expanduser("~/Library/Fonts/NanumGothic.ttf"),
    "C:/Windows/Fonts/malgun.ttf",
]

THEMES = {
    # bg 배경 · title 제목 · text 본문 · accent 강조 · soft 보조 배경 · dark 표지 · muted 흐린 글자 · line 선 · accent2 보조 강조
    "studio": dict(bg="FFFFFF", title="1D1D1F", text="3A3A3C", accent="007AFF", soft="F5F5F7", dark="1D1D1F", muted="8E8E93", line="E5E5EA", accent2="5AC8FA", cover_sub="C7C7CC"),
    "navy":   dict(bg="FFFFFF", title="0B1F3A", text="334155", accent="2563EB", soft="F1F5FB", dark="0B1F3A", muted="8A94A6", line="E2E8F0", accent2="60A5FA", cover_sub="B8C4D9"),
    "blue":   dict(bg="FFFFFF", title="0F2A4A", text="33415C", accent="2563EB", soft="EEF4FF", dark="0F2A4A", muted="8A94A6", line="E2E8F0", accent2="93C5FD", cover_sub="B8C4D9"),
    "green":  dict(bg="FFFFFF", title="14342B", text="374151", accent="16A34A", soft="F0FAF3", dark="14342B", muted="8A958F", line="E3EAE5", accent2="86EFAC", cover_sub="B9CCC2"),
    "warm":   dict(bg="FFFFFF", title="2B2118", text="4A3F35", accent="E8590C", soft="FBF6F1", dark="2B2118", muted="9A8F85", line="EEE6DE", accent2="F4A261", cover_sub="D6C8BA"),
    "claude": dict(bg="FAF9F5", title="1F1E1D", text="3D3D3A", accent="D97757", soft="F0EEE6", dark="262624", muted="8F8D86", line="E6E3DA", accent2="E8A87C", cover_sub="D6D3CB"),
    "dark":   dict(bg="1C1C1E", title="FFFFFF", text="D1D1D6", accent="0A84FF", soft="2C2C2E", dark="000000", muted="8E8E93", line="3A3A3C", accent2="64D2FF", cover_sub="AEAEB2"),
}


def _ensure_dir(path):
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    return os.path.abspath(path)


def _strip_md(s):
    return re.sub(r"\*\*(.+?)\*\*|\*(.+?)\*|`(.+?)`", lambda m: m.group(1) or m.group(2) or m.group(3), str(s))




# ============================================================ 글자 폭 추정 (자동 맞춤·점검 공용)
def _text_w(s, size):
    """글자 폭(pt) 추정: 한글·한자 1em, 영문·숫자 0.55em, 공백 0.3em."""
    w = 0.0
    for ch in str(s):
        o = ord(ch)
        w += size * (1.0 if o >= 0x1100 else 0.3 if ch == " " else 0.62 if ch.isupper() else 0.55)
    return w


def _lines(s, size, width_pt):
    import math
    return sum(max(1, math.ceil(_text_w(part, size) / max(width_pt, 1))) for part in str(s).split("\n"))


def _fit(texts, width_pt, height_pt, base, low, gap=0.55, leading=1.22):
    """[(text, level)] 이 상자(pt)에 들어가는 가장 큰 글자 크기."""
    for size in range(base, low - 1, -1):
        h = 0.0
        for t, lv in texts:
            sz = size - 3 * lv
            h += _lines(t, sz, width_pt - 30 - 24 * lv) * sz * leading + sz * gap
        if h <= height_pt:
            return size
    return low


def _topic_title(t):
    """'모델별 MAE', '중요 변수' 같은 주제형 제목인지 (결론 문장이 아닌지) 대략 판단."""
    t = str(t).strip()
    if not t or re.search(r"(다|요|함|됨|음|임|자|라|까)[.!?]?$", t):
        return False
    return len(t) <= 16 or not re.search(r"\d", t)


# ============================================================ PPTX
def make_pptx(spec, path, font=FONT_KO):
    """슬라이드 스펙(dict)으로 16:9 PPT를 만든다. 글자 크기는 상자에 맞게 자동 조절된다.

    spec = {
      "title": "발표 제목", "subtitle": "부제 · 이름 · 날짜", "theme": "studio|blue|green|dark|claude|navy|warm",
      "slides": [
        {"type": "agenda", "title": "목차", "items": ["배경", "방법", "결과", "제언"]},
        {"type": "section", "title": "1. 배경", "subtitle": "왜 이 문제인가"},
        {"type": "bullets", "title": "핵심 메시지 문장", "bullets": ["항목", ["하위", "하위"]], "takeaway": "한 줄 결론"},
        {"type": "cards", "title": "...", "cards": [["제목", "설명"], ["제목", "설명"], ["제목", "설명"]]},
        {"type": "process", "title": "...", "steps": [["수집", "설명"], ["전처리", "설명"], ["모델링", "설명"]]},
        {"type": "two_column", "title": "...", "left_title": "A", "left": ["..."], "right_title": "B", "right": ["..."]},
        {"type": "table", "title": "...", "table": [["모델", "정확도"], ["트리", "0.91"]], "highlight_row": 1},
        {"type": "chart", "title": "...", "chart": {"type": "bar|line|pie|barh|stacked", "categories": [...],
                                                    "series": {"매출": [10, 20]}, "unit": "%"}, "takeaway": "..."},
        {"type": "stats", "title": "...", "stats": [["92%", "정확도"], ["3.2초", "평균 처리"]]},
        {"type": "text_image", "title": "...", "bullets": ["..."], "image": "그림.png", "caption": "설명"},
        {"type": "image", "title": "...", "image": "/경로/그림.png", "caption": "설명"},
        {"type": "statement", "text": "가장 강조할 한 문장", "sub": "보충 설명"},
        {"type": "quote", "quote": "인용문", "by": "출처"},
        {"type": "end", "title": "감사합니다", "subtitle": "질문 받겠습니다"}
      ]
    }
    모든 내용 슬라이드는 "takeaway"(하단 결론 바)와 "notes"(발표자 노트)를 받을 수 있다.
    만든 뒤 경고(글자 넘침·항목 과다 등)를 출력한다.
    """
    from pptx import Presentation
    from pptx.util import Inches, Pt, Emu
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
    from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_LABEL_POSITION
    from pptx.oxml.ns import qn

    T = THEMES.get(spec.get("theme", "studio"), THEMES["studio"])
    rgb = lambda h: RGBColor.from_string(h)
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    W, H = prs.slide_width, prs.slide_height
    blank = prs.slide_layouts[6]
    warns = []
    PT = lambda emu: emu / 12700.0

    def set_font(run, size, color, bold=False):
        run.font.size = Pt(size); run.font.bold = bold; run.font.color.rgb = rgb(color); run.font.name = font
        rPr = run._r.get_or_add_rPr()
        for tag in ("a:ea", "a:cs"):
            el = rPr.find(qn(tag))
            if el is None:
                el = rPr.makeelement(qn(tag), {}); rPr.append(el)
            el.set("typeface", font)

    def bg(slide, color):
        f = slide.background.fill; f.solid(); f.fore_color.rgb = rgb(color)

    def box(slide, x, y, w, h, text, size, color, bold=False, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP,
            fit=True, low=12, name=None):
        if fit:
            size = _fit([(text, 0)], PT(w), PT(h), size, min(low, size), gap=0.1)
        tb = slide.shapes.add_textbox(x, y, w, h); tf = tb.text_frame; tf.word_wrap = True
        tf.vertical_anchor = anchor
        for m in ("margin_left", "margin_right"):
            setattr(tf, m, Inches(0.05))
        if name:
            tb.name = name
        for i, line in enumerate(str(text).split("\n")):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph(); p.alignment = align
            r = p.add_run(); r.text = _strip_md(line); set_font(r, size, color, bold)
        return tb

    def rect(slide, x, y, w, h, color, shape=MSO_SHAPE.RECTANGLE, radius=None):
        s = slide.shapes.add_shape(shape, x, y, w, h); s.fill.solid(); s.fill.fore_color.rgb = rgb(color)
        s.line.fill.background(); s.shadow.inherit = False
        if radius is not None and shape == MSO_SHAPE.ROUNDED_RECTANGLE:
            s.adjustments[0] = radius
        return s

    state = {"section": ""}
    n_sections = sum(1 for x in spec.get("slides", []) if x.get("type") == "section")

    def header(slide, title, n, kind):
        bg(slide, T["bg"])
        tag = rect(slide, Inches(0.8), Inches(0.62), Inches(0.42), Inches(0.06), T["accent"]); tag.name = "lc@" + kind
        if state["section"] and n_sections >= 2:
            box(slide, Inches(1.35), Inches(0.45), Inches(8), Inches(0.4), state["section"], 12, T["accent"], True, fit=False)
        tsize = 30 if len(title) <= 26 else 26 if len(title) <= 36 else 23
        box(slide, Inches(0.8), Inches(0.85), Inches(11.7), Inches(0.95), title, tsize, T["title"], True,
            anchor=MSO_ANCHOR.MIDDLE, low=20, name="lc:title")
        box(slide, W - Inches(1.4), H - Inches(0.55), Inches(0.9), Inches(0.35), str(n), 11, T["muted"],
            align=PP_ALIGN.RIGHT, fit=False)
        if spec.get("footer"):
            box(slide, Inches(0.8), H - Inches(0.55), Inches(8), Inches(0.35), spec["footer"], 11, T["muted"], fit=False)
        if len(title) > 40:
            warns.append(f"{n}번 슬라이드: 제목이 깁니다({len(title)}자) — 40자 이내 핵심 문장으로")
        if kind != "agenda" and _topic_title(title):
            warns.append(f"{n}번 슬라이드: 제목 '{title}' 이 주제형입니다 — 결론 문장으로 (예: '{title}' → 무엇이 어떻다)")

    def bullets(slide, items, x, y, w, h, size=22, n=None, color=None):
        flat = []
        for it in items:
            if isinstance(it, (list, tuple)):
                flat += [(sub, 1) for sub in it]
            else:
                flat.append((it, 0))
        if not flat:
            return
        size = _fit(flat, PT(w), PT(h), size, 14)
        tb = slide.shapes.add_textbox(x, y, w, h); tb.name = "lc:body"; tf = tb.text_frame; tf.word_wrap = True
        for i, (text, lv) in enumerate(flat):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.level = lv; p.space_after = Pt(size * (0.55 if lv == 0 else 0.3)); p.line_spacing = 1.12
            text = _strip_md(text)
            m = re.match(r"^([^()（）\[\]]{1,24}?)\s*[:：]\s+(.+)$", text)   # "키워드: 설명" → 키워드 굵게
            mark = "●  " if lv == 0 else "–  "
            r0 = p.add_run(); r0.text = ("      " if lv else "") + mark
            set_font(r0, (size - 3 * lv) * (0.55 if lv == 0 else 1), T["accent"] if lv == 0 else T["muted"])
            if m and lv == 0:
                r1 = p.add_run(); r1.text = m.group(1) + "  "; set_font(r1, size, T["title"], True)
                r2 = p.add_run(); r2.text = m.group(2); set_font(r2, size, color or T["text"])
            else:
                r = p.add_run(); r.text = text; set_font(r, size - 3 * lv, (color or T["text"]) if lv else T["title"])
        if n is not None:
            top_level = sum(1 for _, lv in flat if lv == 0)
            if top_level > 6:
                warns.append(f"{n}번 슬라이드: 항목이 {top_level}개 — 6개 이하로 나누거나 cards/table 로")
            if size <= 15:
                warns.append(f"{n}번 슬라이드: 글이 많아 {size}pt 까지 줄었습니다 — 문장을 줄이세요")

    def takeaway(slide, text):
        y = H - Inches(1.45)
        rect(slide, Inches(0.8), y, Inches(11.73), Inches(0.72), T["soft"], MSO_SHAPE.ROUNDED_RECTANGLE, 0.12)
        rect(slide, Inches(0.8), y, Inches(0.09), Inches(0.72), T["accent"])
        box(slide, Inches(1.1), y, Inches(11.2), Inches(0.72), text, 18, T["title"], True,
            anchor=MSO_ANCHOR.MIDDLE, low=13, name="lc:takeaway")

    def picture(slide, img, x, y, w, h):
        if not img or not os.path.exists(img):
            box(slide, x, y, w, Inches(0.8), f"(이미지 없음: {img})", 14, T["muted"], fit=False)
            warns.append(f"이미지 파일이 없습니다: {img}")
            return
        pic = slide.shapes.add_picture(img, x, y)
        r = min(w / pic.width, h / pic.height)
        pic.width, pic.height = int(pic.width * r), int(pic.height * r)
        pic.left = int(x + (w - pic.width) / 2); pic.top = int(y + (h - pic.height) / 2)

    # ---------------- 표지
    s = prs.slides.add_slide(blank); bg(s, T["dark"])
    rect(s, Inches(0.9), Inches(3.35), Inches(0.9), Inches(0.07), T["accent"]).name = "lc@cover"
    box(s, Inches(0.9), Inches(1.3), Inches(11.3), Inches(1.95), spec.get("title", "제목"), 46, "FFFFFF", True,
        anchor=MSO_ANCHOR.BOTTOM, low=30)
    if spec.get("subtitle"):
        box(s, Inches(0.9), Inches(3.65), Inches(11.3), Inches(1.0), spec["subtitle"], 20, T["cover_sub"])
    if spec.get("date") or spec.get("author"):
        box(s, Inches(0.9), H - Inches(1.2), Inches(11.3), Inches(0.5),
            " · ".join(x for x in (spec.get("author"), spec.get("date")) if x), 14, T["cover_sub"], fit=False)

    for n, sl in enumerate(spec.get("slides", []), start=2):
        t = sl.get("type", "bullets"); s = prs.slides.add_slide(blank)
        has_take = bool(sl.get("takeaway")) and t not in ("section", "end", "quote", "statement")
        top, left, cw = Inches(2.0), Inches(0.8), Inches(11.73)
        ch = H - top - (Inches(1.75) if has_take else Inches(0.85))
        if t in ("section", "end"):
            if t == "section":
                state["section"] = sl.get("title", "")
            bg(s, T["accent"] if t == "section" else T["dark"])
            tag = rect(s, Inches(0.9), Inches(2.45), Inches(0.9), Inches(0.07), "FFFFFF"); tag.name = "lc@" + t
            box(s, Inches(0.9), Inches(2.7), Inches(11.5), Inches(1.5), sl.get("title", ""), 42, "FFFFFF", True,
                align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, low=28)
            if sl.get("subtitle"):
                box(s, Inches(0.9), Inches(4.2), Inches(11.5), Inches(0.9), sl["subtitle"], 20, "F2F2F2")
        elif t == "statement":
            bg(s, T["soft"]); rect(s, Inches(0.9), Inches(2.3), Inches(0.9), Inches(0.07), T["accent"]).name = "lc@statement"
            box(s, Inches(0.9), Inches(2.6), Inches(11.5), Inches(2.4), sl.get("text") or sl.get("title", ""), 40,
                T["title"], True, low=26)
            if sl.get("sub"):
                box(s, Inches(0.9), Inches(5.1), Inches(11.5), Inches(1.0), sl["sub"], 20, T["text"])
        elif t == "quote":
            bg(s, T["soft"])
            box(s, Inches(1.0), Inches(0.9), Inches(1.2), Inches(1.5), "“", 110, T["accent"], True, fit=False).name = "lc@quote"
            box(s, Inches(1.5), Inches(2.3), Inches(10.3), Inches(2.6), sl.get("quote", ""), 32, T["title"], True, low=22)
            box(s, Inches(1.5), Inches(5.2), Inches(10.3), Inches(0.6), "— " + sl.get("by", ""), 18, T["text"], fit=False)
        else:
            header(s, sl.get("title", ""), n, t)
            if t == "bullets":
                bullets(s, sl.get("bullets", []), left, top, cw, ch, 24, n)
            elif t == "agenda":
                items = sl.get("items") or sl.get("bullets") or []
                cols = 2 if len(items) > 4 else 1
                per = -(-len(items) // cols); rowh = min(Inches(1.05), int(ch / max(per, 1)))
                colw = int((cw - Inches(0.5) * (cols - 1)) / cols)
                for i, it in enumerate(items):
                    c, r = divmod(i, per); x = left + c * (colw + Inches(0.5)); y = top + r * rowh
                    box(s, x, y, Inches(1.1), rowh, f"{i + 1:02d}", 30, T["accent"], True, anchor=MSO_ANCHOR.MIDDLE, fit=False)
                    box(s, x + Inches(1.2), y, colw - Inches(1.2), rowh, it, 22, T["title"], True, anchor=MSO_ANCHOR.MIDDLE, low=15)
                    ln = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, x, y + rowh, x + colw, y + rowh)
                    ln.line.color.rgb = rgb(T["line"]); ln.line.width = Pt(0.75)
            elif t == "cards":
                cards = [c if isinstance(c, (list, tuple)) else [c.get("title", ""), c.get("body", "")] for c in sl.get("cards", [])][:6]
                k = len(cards) or 1; cols = k if k <= 4 else 3; rows = -(-k // cols); gap = Inches(0.3)
                bw = int((cw - gap * (cols - 1)) / cols)
                longest = max([len(str(b)) for _, b in cards] or [0])
                need = Inches(2.1) + Pt(16 * 1.3) * max(2, _lines("가" * longest, 16, PT(bw - Inches(0.6)) - 14))
                bh = min(int((ch - gap * (rows - 1)) / rows), max(int(need), Inches(2.8)))
                for i, (ttl, body) in enumerate(cards):
                    r, c = divmod(i, cols); x = left + c * (bw + gap); y = top + r * (bh + gap)
                    rect(s, x, y, bw, bh, T["soft"], MSO_SHAPE.ROUNDED_RECTANGLE, 0.06)
                    rect(s, x + Inches(0.3), y + Inches(0.35), Inches(0.5), Inches(0.5), T["accent"], MSO_SHAPE.OVAL)
                    box(s, x + Inches(0.3), y + Inches(0.35), Inches(0.5), Inches(0.5), str(i + 1), 16, "FFFFFF", True,
                        PP_ALIGN.CENTER, MSO_ANCHOR.MIDDLE, fit=False)
                    box(s, x + Inches(0.3), y + Inches(1.0), bw - Inches(0.6), Inches(0.75), ttl, 21, T["title"], True, low=15)
                    box(s, x + Inches(0.3), y + Inches(1.8), bw - Inches(0.6), bh - Inches(2.0), body, 16, T["text"], low=12, name="lc:body")
            elif t == "process":
                steps = [st if isinstance(st, (list, tuple)) else [st, ""] for st in sl.get("steps", [])][:6]
                k = len(steps) or 1; gap = Inches(0.25); bw = int((cw - gap * (k - 1)) / k); cy = top + Inches(0.45)
                ln = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, left + bw // 2, cy, left + cw - bw // 2, cy)
                ln.line.color.rgb = rgb(T["line"]); ln.line.width = Pt(2)
                for i, (lab, desc) in enumerate(steps):
                    x = left + i * (bw + gap)
                    rect(s, x + bw // 2 - Inches(0.42), cy - Inches(0.42), Inches(0.84), Inches(0.84), T["accent"], MSO_SHAPE.OVAL)
                    box(s, x + bw // 2 - Inches(0.42), cy - Inches(0.42), Inches(0.84), Inches(0.84), str(i + 1), 20, "FFFFFF",
                        True, PP_ALIGN.CENTER, MSO_ANCHOR.MIDDLE, fit=False)
                    box(s, x, cy + Inches(0.65), bw, Inches(0.7), lab, 20, T["title"], True, PP_ALIGN.CENTER, low=14)
                    box(s, x + Inches(0.1), cy + Inches(1.4), bw - Inches(0.2), ch - Inches(1.9), desc, 15, T["text"],
                        align=PP_ALIGN.CENTER, low=11, name="lc:body")
            elif t == "two_column":
                half = int((cw - Inches(0.4)) / 2)
                nmax = max(len(sl.get("left", [])), len(sl.get("right", [])))
                ch = min(ch, max(Inches(2.8), Inches(1.5) + Inches(0.62) * nmax))
                for i, side in enumerate(("left", "right")):
                    x = left + i * (half + Inches(0.4))
                    rect(s, x, top, half, ch, T["soft"], MSO_SHAPE.ROUNDED_RECTANGLE, 0.05)
                    rect(s, x, top, half, Inches(0.08), T["accent"] if i == 0 else T["title"])
                    box(s, x + Inches(0.35), top + Inches(0.3), half - Inches(0.7), Inches(0.65),
                        sl.get(side + "_title", ""), 22, T["accent"] if i == 0 else T["title"], True, low=15)
                    bullets(s, sl.get(side, []), x + Inches(0.35), top + Inches(1.05), half - Inches(0.7), ch - Inches(1.25), 19, n)
            elif t == "table":
                data = [[_strip_md(v) for v in r] for r in (sl.get("table") or [[""]])]
                rows, cols = len(data), max(len(r) for r in data)
                fs = 16 if rows <= 6 else 14 if rows <= 9 else 12
                rowh = Inches(0.52 if fs >= 14 else 0.42)
                lens = [max(len(str(r[c])) if c < len(r) else 0 for r in data) + 4 for c in range(cols)]
                shp = s.shapes.add_table(rows, cols, left, top, cw, min(rowh * rows, ch)); shp.name = "lc:table"
                tbl = shp.table
                for c in range(cols):
                    tbl.columns[c].width = int(cw * lens[c] / sum(lens))
                hl = sl.get("highlight_row")
                numre = re.compile(r"^[-+]?[\d,.]+\s*[%배원개명건초분점대]?$")
                numcol = [rows > 1 and all(numre.match((r[c] if c < len(r) else "").strip() or "0") for r in data[1:]) for c in range(cols)]
                for r in range(rows):
                    tbl.rows[r].height = rowh
                    for c in range(cols):
                        cell = tbl.cell(r, c); cell.text = ""; cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                        val = data[r][c] if c < len(data[r]) else ""
                        p = cell.text_frame.paragraphs[0]
                        if numcol[c]:
                            p.alignment = PP_ALIGN.RIGHT
                        run = p.add_run(); run.text = str(val)
                        is_hl = hl is not None and r == hl
                        set_font(run, fs, "FFFFFF" if r == 0 else (T["accent"] if is_hl else T["text"]), r == 0 or c == 0 or is_hl)
                        cell.fill.solid()
                        cell.fill.fore_color.rgb = rgb(T["title"] if r == 0 else (T["soft"] if (r % 2 == 0 or is_hl) else T["bg"]))
                if rows > 12:
                    warns.append(f"{n}번 슬라이드: 표가 {rows}행 — 핵심 행만 남기거나 나누세요")
            elif t == "chart":
                c = sl.get("chart", {}); cd = CategoryChartData(); cd.categories = [str(x) for x in c.get("categories", [])]
                series = c.get("series", {})
                for name, vals in series.items():
                    cd.add_series(name, [float(v) if v is not None else None for v in vals])
                ctype = c.get("type", "bar")
                kind = {"bar": XL_CHART_TYPE.COLUMN_CLUSTERED, "line": XL_CHART_TYPE.LINE_MARKERS,
                        "pie": XL_CHART_TYPE.DOUGHNUT, "barh": XL_CHART_TYPE.BAR_CLUSTERED,
                        "stacked": XL_CHART_TYPE.COLUMN_STACKED}.get(ctype, XL_CHART_TYPE.COLUMN_CLUSTERED)
                cwid = cw if not sl.get("bullets") else int(cw * 0.62)
                gf = s.shapes.add_chart(kind, left, top, cwid, ch, cd); gf.name = "lc:chart"; chart = gf.chart
                chart.font.name = font; chart.font.size = Pt(13); chart.font.color.rgb = rgb(T["text"])
                from lxml import etree
                cs = chart._chartSpace
                sp = cs.find(qn("c:spPr"))
                if sp is None:
                    sp = etree.SubElement(cs, qn("c:spPr"))
                    cs.remove(sp); cs.insert(cs.index(cs.find(qn("c:chart"))) + 1, sp)
                for ch_ in list(sp):
                    sp.remove(ch_)
                etree.SubElement(sp, qn("a:noFill")); ln_ = etree.SubElement(sp, qn("a:ln")); etree.SubElement(ln_, qn("a:noFill"))
                chart.has_legend = len(series) > 1 or ctype == "pie"
                if chart.has_legend:
                    chart.legend.position = XL_LEGEND_POSITION.BOTTOM if ctype != "pie" else XL_LEGEND_POSITION.RIGHT
                    chart.legend.include_in_layout = False; chart.legend.font.size = Pt(13)
                palette = [T["accent"], T["title"], T["muted"], T["accent2"], "A3A3A3", "6B7280"]
                plot = chart.plots[0]
                if ctype != "pie":
                    va = chart.value_axis; va.has_major_gridlines = True
                    va.major_gridlines.format.line.color.rgb = rgb(T["line"]); va.format.line.fill.background()
                    va.tick_labels.font.size = Pt(12); chart.category_axis.tick_labels.font.size = Pt(13)
                    chart.category_axis.format.line.color.rgb = rgb(T["line"])
                    if c.get("unit"):
                        va.tick_labels.number_format = '0"' + c["unit"] + '"'; va.tick_labels.number_format_is_linked = False
                    if ctype in ("bar", "barh", "stacked"):
                        plot.gap_width = 70
                    for i, ser in enumerate(plot.series):
                        col = palette[i % len(palette)]
                        if ctype == "line":
                            ser.format.line.color.rgb = rgb(col); ser.format.line.width = Pt(3); ser.smooth = False
                            ser.marker.format.fill.solid(); ser.marker.format.fill.fore_color.rgb = rgb(col)
                        else:
                            ser.format.fill.solid(); ser.format.fill.fore_color.rgb = rgb(col)
                    if len(series) == 1 and len(c.get("categories", [])) <= 12 and ctype != "stacked":
                        plot.has_data_labels = True; dl = plot.data_labels; dl.font.size = Pt(12); dl.font.color.rgb = rgb(T["title"])
                        dl.number_format = '#,##0.##' + (('"' + c["unit"] + '"') if c.get("unit") else ""); dl.number_format_is_linked = False
                        if ctype in ("bar", "barh"):
                            dl.position = XL_LABEL_POSITION.OUTSIDE_END
                        hi = c.get("highlight")
                        if hi is not None and ctype in ("bar", "barh"):
                            cats = [str(x) for x in c.get("categories", [])]
                            idx = cats.index(str(hi)) if str(hi) in cats else (hi if isinstance(hi, int) else None)
                            if idx is not None:
                                for j in range(len(cats)):
                                    pt = plot.series[0].points[j]; pt.format.fill.solid()
                                    pt.format.fill.fore_color.rgb = rgb(T["accent"] if j == idx else "C7C7CC")
                else:
                    plot.has_data_labels = True; plot.data_labels.number_format = '0%'; plot.data_labels.show_percentage = True
                    plot.data_labels.font.size = Pt(13); plot.data_labels.font.color.rgb = rgb("FFFFFF")
                    for j in range(len(c.get("categories", []))):
                        pt = plot.series[0].points[j]; pt.format.fill.solid(); pt.format.fill.fore_color.rgb = rgb(palette[j % len(palette)])
                if sl.get("bullets"):
                    bullets(s, sl["bullets"], left + cwid + Inches(0.4), top, cw - cwid - Inches(0.4), ch, 18, n)
            elif t == "text_image":
                half = int(cw * 0.48)
                bullets(s, sl.get("bullets", []), left, top, half, ch, 21, n)
                picture(s, sl.get("image"), left + half + Inches(0.4), top, cw - half - Inches(0.4), ch - Inches(0.5))
                if sl.get("caption"):
                    box(s, left + half + Inches(0.4), top + ch - Inches(0.45), cw - half - Inches(0.4), Inches(0.4),
                        sl["caption"], 12, T["muted"], align=PP_ALIGN.CENTER, fit=False)
            elif t == "image":
                picture(s, sl.get("image"), left, top, cw, ch - Inches(0.5))
                if sl.get("caption"):
                    box(s, left, top + ch - Inches(0.45), cw, Inches(0.4), sl["caption"], 13, T["muted"], align=PP_ALIGN.CENTER, fit=False)
            elif t == "stats":
                st = [x if isinstance(x, (list, tuple)) else [x.get("value", ""), x.get("label", "")] for x in sl.get("stats", [])]
                if len(st) > 4:
                    warns.append(f"{n}번 슬라이드: stats 는 4개까지 — {len(st)}개 중 앞 4개만 표시 (나머지는 chart 로)")
                st = st[:4]
                k = max(len(st), 1); gap = Inches(0.3); bw = int((cw - gap * (k - 1)) / k)
                bh = min(ch, Inches(3.4)); y0 = top + int((ch - bh) / 2)
                for i, item in enumerate(st):
                    num, label = str(item[0]), str(item[1] if len(item) > 1 else ""); desc = item[2] if len(item) > 2 else ""
                    if not re.search(r"\d", num) and re.search(r"\d", label):
                        num, label = label, num
                        warns.append(f"{n}번 슬라이드: stats 는 [숫자, 이름, 설명] 순서 — 자동으로 바꿔 넣었습니다")
                    x = left + i * (bw + gap)
                    rect(s, x, y0, bw, bh, T["soft"], MSO_SHAPE.ROUNDED_RECTANGLE, 0.06)
                    box(s, x + Inches(0.2), y0 + Inches(0.35), bw - Inches(0.4), Inches(1.4), num, 54, T["accent"], True,
                        PP_ALIGN.CENTER, MSO_ANCHOR.MIDDLE, low=28)
                    box(s, x + Inches(0.2), y0 + Inches(1.8), bw - Inches(0.4), Inches(0.6), label, 19, T["title"], True, PP_ALIGN.CENTER, low=13)
                    if desc:
                        box(s, x + Inches(0.25), y0 + Inches(2.4), bw - Inches(0.5), bh - Inches(2.5), desc, 14, T["text"],
                            align=PP_ALIGN.CENTER, low=11)
            else:
                warns.append(f"{n}번 슬라이드: 알 수 없는 type '{t}' → bullets 로 처리")
                bullets(s, sl.get("bullets", []), left, top, cw, ch, 24, n)
            if has_take:
                takeaway(s, sl["takeaway"])
        if sl.get("notes"):
            s.notes_slide.notes_text_frame.text = sl["notes"]
    path = _ensure_dir(path); prs.save(path)
    print(f"저장: {path} ({len(prs.slides)}장)")
    for w in warns:
        print("⚠️ ", w)
    return path


# ============================================================ 공용 마크다운 파서
def _parse_md(text):
    """마크다운을 블록 목록으로: (kind, data). kind: h1..h3, p, ul, ol, code, table, hr, quote, img"""
    lines, out, i = text.replace("\r", "").split("\n"), [], 0
    sep = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
    cells = lambda l: [c.strip() for c in l.strip().strip("|").split("|")]
    while i < len(lines):
        l = lines[i]
        if l.strip().startswith("```"):
            code = []; i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"): code.append(lines[i]); i += 1
            out.append(("code", "\n".join(code))); i += 1; continue
        if not l.strip(): i += 1; continue
        m = re.match(r"^(#{1,6})\s+(.*)", l)
        if m: out.append(("h%d" % min(len(m.group(1)), 3), m.group(2))); i += 1; continue
        m = re.match(r"^!\[(.*?)\]\((.+?)\)", l.strip())
        if m: out.append(("img", (m.group(2), m.group(1)))); i += 1; continue
        if re.match(r"^\s*([-*_])\s*\1\s*\1", l): out.append(("hr", None)); i += 1; continue
        if "|" in l and i + 1 < len(lines) and sep.match(lines[i + 1]):
            rows = [cells(l)]; i += 2
            while i < len(lines) and "|" in lines[i] and lines[i].strip(): rows.append(cells(lines[i])); i += 1
            out.append(("table", rows)); continue
        if l.lstrip().startswith(">"):
            q = []
            while i < len(lines) and lines[i].lstrip().startswith(">"): q.append(lines[i].lstrip()[1:].strip()); i += 1
            out.append(("quote", " ".join(q))); continue
        m = re.match(r"^(\s*)([-*+]|\d+[.)])\s+(.*)", l)
        if m:
            kind = "ol" if m.group(2)[0].isdigit() else "ul"; items = []
            while i < len(lines):
                m = re.match(r"^(\s*)([-*+]|\d+[.)])\s+(.*)", lines[i])
                if not m: break
                items.append((len(m.group(1)) // 2, m.group(3))); i += 1
            out.append((kind, items)); continue
        p = []
        while i < len(lines) and lines[i].strip() and not re.match(r"^\s*(```|#{1,6}\s|>|[-*+]\s|\d+[.)]\s|!\[)", lines[i]):
            p.append(lines[i].strip()); i += 1
        if not p: p.append(lines[i].strip()); i += 1
        out.append(("p", " ".join(p)))
    return out




# ============================================================ PDF
_FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")


def _ko_ttf():
    for f in _TTF_CANDIDATES:
        if os.path.exists(f): return f
    return None


def _pdf_fonts():
    """(본문, 굵게) 폰트 이름. 변환해 둔 Apple SD Gothic Neo 가 있으면 그걸 쓴다."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    have = pdfmetrics.getRegisteredFontNames()
    reg, bold = os.path.join(_FONT_DIR, "SDGothic-Regular.ttf"), os.path.join(_FONT_DIR, "SDGothic-Bold.ttf")
    if not (os.path.exists(reg) and os.path.exists(bold)):      # 배포판: 무료 글꼴 나눔고딕 (OFL)
        reg, bold = os.path.join(_FONT_DIR, "NanumGothic-Regular.ttf"), os.path.join(_FONT_DIR, "NanumGothic-Bold.ttf")
    if os.path.exists(reg) and os.path.exists(bold):
        if "KO" not in have:
            pdfmetrics.registerFont(TTFont("KO", reg)); pdfmetrics.registerFont(TTFont("KOB", bold))
            from reportlab.lib.fonts import addMapping
            addMapping("KO", 0, 0, "KO"); addMapping("KO", 1, 0, "KOB"); addMapping("KO", 0, 1, "KO"); addMapping("KO", 1, 1, "KOB")
        return "KO", "KOB"
    if "KO" not in have:
        ttf = _ko_ttf()
        if not ttf:
            return "Helvetica", "Helvetica-Bold"
        pdfmetrics.registerFont(TTFont("KO", ttf))
    return "KO", "KO"


def make_pdf(markdown, path, title=None, accent="#007AFF", subtitle=None, author=None, date=None, cover=None, toc=False):
    """마크다운을 A4 보고서 PDF로 만든다.

    지원: # ## ### 제목, 문단, **굵게**, `코드`, 목록(중첩), 번호 목록, 표, 코드블록, 인용(>),
          강조 상자(> **참고:** ... / > [!NOTE] ...), 이미지 ![설명](경로), 구분선(---), 쪽 나눔(<!-- pagebreak -->)
    cover=True 면 표지 쪽(제목·부제·작성자·날짜)을 따로 만든다 (title 이 있고 문서가 길면 자동).
    toc=True 면 ## 제목으로 목차를 만든다.
    """
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Preformatted,
                                    HRFlowable, Image, ListFlowable, ListItem, PageBreak, KeepTogether, CondPageBreak)
    R, B = _pdf_fonts()
    acc = colors.HexColor(accent)
    ink, body, muted, soft, line = (colors.HexColor(x) for x in ("#1D1D1F", "#333336", "#86868B", "#F5F5F7", "#D2D2D7"))
    st = lambda name, **kw: ParagraphStyle(name, fontName=kw.pop("fontName", R), wordWrap="CJK", textColor=kw.pop("textColor", body), **kw)
    S = {"h1": st("h1", fontName=B, fontSize=19, leading=26, spaceBefore=16, spaceAfter=8, textColor=ink),
         "h2": st("h2", fontName=B, fontSize=14.5, leading=21, spaceBefore=14, spaceAfter=6, textColor=ink),
         "h3": st("h3", fontName=B, fontSize=12, leading=17, spaceBefore=10, spaceAfter=4, textColor=acc),
         "p": st("p", fontSize=10.5, leading=17.5, spaceAfter=7),
         "li": st("li", fontSize=10.5, leading=17, spaceAfter=2),
         "quote": st("q", fontSize=10.5, leading=17, textColor=colors.HexColor("#555558")),
         "cell": st("c", fontSize=9.3, leading=13), "cellh": st("ch", fontName=B, fontSize=9.3, leading=13, textColor=colors.white),
         "cap": st("cap", fontSize=8.8, leading=12, textColor=muted, alignment=1, spaceAfter=10),
         "toc": st("toc", fontSize=11, leading=20)}

    def inl(s):
        s = str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
        s = re.sub(r"`(.+?)`", r'<font backColor="#EEEEF0" color="#C7254E">\1</font>', s)
        s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?!\w)", r"\1", s)
        return s

    blocks = _parse_md(markdown.replace("<!-- pagebreak -->", "\n@@PAGEBREAK@@\n"))
    long_doc = len(markdown) > 3500
    use_cover = bool(title) and (cover if cover is not None else long_doc)
    story = []
    if use_cover:
        story += [Spacer(1, 70 * mm), HRFlowable(width=18 * mm, thickness=3, color=acc, hAlign="LEFT", spaceAfter=10),
                  Paragraph(inl(title), st("ct", fontName=B, fontSize=28, leading=38, textColor=ink, spaceAfter=10))]
        if subtitle:
            story.append(Paragraph(inl(subtitle), st("cs", fontSize=14, leading=21, textColor=colors.HexColor("#555558"))))
        meta = " · ".join(x for x in (author, date) if x)
        if meta:
            story += [Spacer(1, 70 * mm), Paragraph(inl(meta), st("cm", fontSize=11, leading=16, textColor=muted))]
        story.append(PageBreak())
    elif title:
        story += [Paragraph(inl(title), st("t", fontName=B, fontSize=23, leading=31, textColor=ink, spaceAfter=4))]
        if subtitle or author or date:
            story.append(Paragraph(inl(" · ".join(x for x in (subtitle, author, date) if x)),
                                   st("ts", fontSize=10.5, leading=15, textColor=muted, spaceAfter=6)))
        story += [HRFlowable(width="100%", color=acc, thickness=1.6, spaceBefore=4, spaceAfter=12)]
    if toc:
        heads = [d for k, d in blocks if k == "h2"]
        if heads:
            story += [Paragraph("목차", S["h1"])] + [Paragraph(f'<font color="{accent}">{i:02d}</font>&nbsp;&nbsp;&nbsp;{inl(h)}', S["toc"])
                                                    for i, h in enumerate(heads, 1)] + [PageBreak()]

    def list_flow(items, ordered):
        flows = []
        for lv, t in items:
            flows.append(ListItem(Paragraph(inl(t), S["li"]), leftIndent=14 + lv * 14, value=None,
                                  bulletColor=acc if lv == 0 else muted))
        return ListFlowable(flows, bulletType="1" if ordered else "bullet", start=1 if ordered else None,
                            bulletFontName=B if ordered else R, bulletFontSize=9.5, leftIndent=16,
                            bulletColor=acc, spaceAfter=6)

    W_ = 170 * mm
    for kind, d in blocks:
        if kind == "p" and d.strip() == "@@PAGEBREAK@@":
            story.append(PageBreak()); continue
        if kind == "h1":
            story += [CondPageBreak(40 * mm), Paragraph(inl(d), S["h1"]),
                      HRFlowable(width="100%", thickness=0.6, color=line, spaceAfter=6)]
        elif kind == "h2":
            story += [CondPageBreak(30 * mm), Paragraph(inl(d), S["h2"])]
        elif kind == "h3":
            story += [CondPageBreak(20 * mm), Paragraph(inl(d), S["h3"])]
        elif kind == "p":
            story.append(Paragraph(inl(d), S["p"]))
        elif kind in ("ul", "ol"):
            story.append(list_flow(d, kind == "ol"))
        elif kind == "code":
            story.append(Preformatted(d, ParagraphStyle("code", fontName="Courier" if not re.search("[가-힣]", d) else R,
                         fontSize=8.4, leading=11.5, backColor=colors.HexColor("#F6F8FA"), borderPadding=(7, 8, 7, 8),
                         borderColor=line, borderWidth=0.5, leftIndent=8, rightIndent=8, spaceBefore=4, spaceAfter=10)))
        elif kind == "table":
            ncol = max(len(r) for r in d)
            lens = [min(max((len(r[c]) if c < len(r) else 0) for r in d) + 3, 40) for c in range(ncol)]
            widths = [W_ * l / sum(lens) for l in lens]
            num = re.compile(r"^[-+]?[\d,.]+\s*[%배원개명건초분점대]?$")
            numcol = [len(d) > 1 and all(num.match((r[c] if c < len(r) else "").strip() or "0") for r in d[1:]) for c in range(ncol)]
            rows = []
            for ri, r in enumerate(d):
                row = []
                for c in range(ncol):
                    v = r[c] if c < len(r) else ""
                    sty = S["cellh"] if ri == 0 else S["cell"]
                    if numcol[c]:
                        sty = ParagraphStyle("cnh", parent=sty, alignment=2)
                    if ri and numcol[c]:
                        sty = ParagraphStyle("cn", parent=S["cell"], alignment=2)
                    row.append(Paragraph(inl(v), sty))
                rows.append(row)
            t = Table(rows, repeatRows=1, colWidths=widths, hAlign="LEFT")
            t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), ink),
                                   ("LINEBELOW", (0, 0), (-1, -1), 0.4, line),
                                   ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, soft]),
                                   ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 5),
                                   ("BOTTOMPADDING", (0, 0), (-1, -1), 5), ("LEFTPADDING", (0, 0), (-1, -1), 6)]))
            story += [t, Spacer(1, 10)]
        elif kind == "quote":
            m = re.match(r"^\s*(\[!(\w+)\]|\*\*([^*]{1,12}?)[:：]?\*\*[:：]?)\s*(.*)$", d)
            if m:
                label = (m.group(2) or m.group(3) or "").strip()
                label = {"NOTE": "참고", "TIP": "팁", "WARNING": "주의", "IMPORTANT": "중요"}.get(label.upper(), label)
                txt = f'<b>{inl(label)}</b>&nbsp;&nbsp;{inl(m.group(4))}'
                bgc = colors.HexColor("#FFF4E5") if label in ("주의", "경고") else colors.HexColor("#EEF5FF")
                barc = colors.HexColor("#FF9500") if label in ("주의", "경고") else acc
            else:
                txt, bgc, barc = inl(d), soft, line
            t = Table([[Paragraph(txt, S["quote"])]], colWidths=[W_])
            t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), bgc), ("LINEBEFORE", (0, 0), (0, -1), 3, barc),
                                   ("LEFTPADDING", (0, 0), (-1, -1), 10), ("TOPPADDING", (0, 0), (-1, -1), 7),
                                   ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
            story += [t, Spacer(1, 8)]
        elif kind == "hr":
            story.append(HRFlowable(width="100%", color=line, spaceBefore=6, spaceAfter=6))
        elif kind == "img":
            src, alt = d
            if os.path.exists(src):
                img = Image(src); r = min(W_ * 0.85 / img.drawWidth, 88 * mm / img.drawHeight, 1)
                img.drawWidth *= r; img.drawHeight *= r
                story.append(KeepTogether([img] + ([Paragraph(inl(alt), S["cap"])] if alt else [Spacer(1, 8)])))
            else:
                story.append(Paragraph(f"(이미지 없음: {inl(src)})", S["cap"]))

    def deco(canvas, doc):
        canvas.saveState()
        if use_cover and doc.page == 1:
            canvas.restoreState(); return
        canvas.setFont(R, 8); canvas.setFillColor(muted)
        canvas.drawRightString(A4[0] - 20 * mm, 12 * mm, str(doc.page))
        if title:
            canvas.drawString(20 * mm, 12 * mm, re.sub(r"[*`]", "", title)[:60])
        canvas.setStrokeColor(line); canvas.setLineWidth(0.4); canvas.line(20 * mm, 16 * mm, A4[0] - 20 * mm, 16 * mm)
        canvas.restoreState()

    path = _ensure_dir(path)
    SimpleDocTemplate(path, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=20 * mm,
                      bottomMargin=22 * mm, title=title or "", author=author or "").build(story, onFirstPage=deco, onLaterPages=deco)
    print(f"저장: {path}")
    return path



# ============================================================ DOCX
def make_docx(markdown, path, title=None, font="맑은 고딕"):
    """마크다운 텍스트를 Word(.docx)로 만든다."""
    from docx import Document
    from docx.shared import Pt, RGBColor, Cm
    from docx.oxml.ns import qn
    doc = Document()
    for sec in doc.sections: sec.left_margin = sec.right_margin = Cm(2.2)

    def kfont(style_or_run, size=None):
        f = style_or_run.font; f.name = font
        if size: f.size = Pt(size)
        el = style_or_run.element if hasattr(style_or_run, "element") else style_or_run._element
        rpr = el.get_or_add_rPr(); rf = rpr.find(qn("w:rFonts"))
        if rf is None: rf = rpr.makeelement(qn("w:rFonts"), {}); rpr.append(rf)
        rf.set(qn("w:eastAsia"), font)

    for name in ("Normal", "Heading 1", "Heading 2", "Heading 3", "Title", "List Bullet", "List Number"):
        try: kfont(doc.styles[name], 10.5 if name == "Normal" else None)
        except KeyError: pass

    def runs(par, text):
        for part in re.split(r"(\*\*.+?\*\*|`.+?`)", text):
            if not part: continue
            if part.startswith("**"): r = par.add_run(part[2:-2]); r.bold = True
            elif part.startswith("`"): r = par.add_run(part[1:-1]); r.font.name = "Menlo"
            else: r = par.add_run(part)

    if title: doc.add_heading(title, 0)
    for kind, d in _parse_md(markdown):
        if kind in ("h1", "h2", "h3"): doc.add_heading(d, int(kind[1]))
        elif kind == "p": runs(doc.add_paragraph(), d)
        elif kind in ("ul", "ol"):
            for lv, t in d:
                p = doc.add_paragraph(style="List Bullet" if kind == "ul" else "List Number")
                p.paragraph_format.left_indent = Cm(0.63 * (lv + 1)); runs(p, t)
        elif kind == "code":
            p = doc.add_paragraph(); r = p.add_run(d); r.font.name = "Menlo"; r.font.size = Pt(9)
        elif kind == "table":
            ncol = max(len(r) for r in d); t = doc.add_table(rows=len(d), cols=ncol); t.style = "Light Grid Accent 1"
            for i, row in enumerate(d):
                for j in range(ncol):
                    c = t.cell(i, j); c.text = ""; runs(c.paragraphs[0], row[j] if j < len(row) else "")
                    if i == 0:
                        for r in c.paragraphs[0].runs: r.bold = True
        elif kind == "quote":
            p = doc.add_paragraph(style="Intense Quote") if "Intense Quote" in [s.name for s in doc.styles] else doc.add_paragraph()
            runs(p, d)
        elif kind == "img" and os.path.exists(d[0]):
            doc.add_picture(d[0], width=Cm(15))
            if d[1]: doc.add_paragraph(d[1]).alignment = 1
        elif kind == "hr": doc.add_paragraph("─" * 30)
    path = _ensure_dir(path); doc.save(path)
    return path


# ============================================================ XLSX
def make_xlsx(sheets, path):
    """sheets = {"시트이름": [[머리글...], [행...], ...]} -> 서식 있는 엑셀. 숫자 문자열은 숫자로 저장."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    wb = Workbook(); wb.remove(wb.active)
    thin = Side(style="thin", color="DDDDDD")
    for name, rows in sheets.items():
        ws = wb.create_sheet(str(name)[:31])
        for r in rows:
            ws.append([_num(v) for v in r])
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="007AFF")
            c.alignment = Alignment(horizontal="center", vertical="center")
        for row in ws.iter_rows():
            for c in row: c.border = Border(top=thin, bottom=thin, left=thin, right=thin)
        for i, col in enumerate(ws.columns, 1):
            width = max(len(str(c.value or "")) * (2 if re.search("[가-힣]", str(c.value or "")) else 1.1) for c in col)
            ws.column_dimensions[get_column_letter(i)].width = min(max(10, width + 2), 60)
        ws.freeze_panes = "A2"
    path = _ensure_dir(path); wb.save(path)
    return path


def _num(v):
    if isinstance(v, str):
        s = v.replace(",", "").strip()
        try: return int(s) if re.fullmatch(r"-?\d+", s) else float(s) if re.fullmatch(r"-?\d*\.\d+", s) else v
        except ValueError: return v
    return v


# ============================================================ 차트 이미지
def make_chart(chart, path, title=None):
    """chart = {"type": "bar|line|pie|barh|scatter", "categories": [...], "series": {"이름": [값...]}} -> PNG"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    ttf = _ko_ttf()
    if ttf:
        font_manager.fontManager.addfont(ttf); plt.rcParams["font.family"] = font_manager.FontProperties(fname=ttf).get_name()
    plt.rcParams["axes.unicode_minus"] = False
    pal = ["#007AFF", "#FF9500", "#34C759", "#AF52DE", "#FF2D55", "#5AC8FA"]
    fig, ax = plt.subplots(figsize=(10, 5.6), dpi=150)
    cats, series, kind = chart.get("categories", []), chart.get("series", {}), chart.get("type", "bar")
    if kind == "pie":
        name, vals = next(iter(series.items())); ax.pie(vals, labels=cats, autopct="%1.1f%%", colors=pal, startangle=90)
    else:
        n = len(series); w = 0.8 / max(n, 1)
        for i, (name, vals) in enumerate(series.items()):
            if kind == "line": ax.plot(cats, vals, marker="o", label=name, color=pal[i % 6], linewidth=2.2)
            elif kind == "scatter": ax.scatter(cats, vals, label=name, color=pal[i % 6])
            elif kind == "barh": ax.barh([j + i * w for j in range(len(cats))], vals, w, label=name, color=pal[i % 6])
            else: ax.bar([j + i * w for j in range(len(cats))], vals, w, label=name, color=pal[i % 6])
        if kind in ("bar", "barh"):
            (ax.set_yticks if kind == "barh" else ax.set_xticks)([j + w * (n - 1) / 2 for j in range(len(cats))])
            (ax.set_yticklabels if kind == "barh" else ax.set_xticklabels)(cats)
        ax.spines[["top", "right"]].set_visible(False); ax.grid(axis="y" if kind != "barh" else "x", alpha=0.3)
        if n > 1: ax.legend(frameon=False)
    if title or chart.get("title"): ax.set_title(title or chart["title"], fontsize=15, pad=12)
    fig.tight_layout(); path = _ensure_dir(path); fig.savefig(path); plt.close(fig)
    return path


if __name__ == "__main__":
    print(__doc__)


# ============================================================ 결과물 자동 점검
def check_pptx(path):
    """만든 PPT를 열어 문제(글자 넘침·과밀·반복 레이아웃·빈 제목·없는 이미지)를 찾아 문자열로 돌려준다."""
    from pptx import Presentation
    prs = Presentation(path)
    issues, kinds = [], []
    for i, s in enumerate(prs.slides, 1):
        kind = next((sh.name[3:] for sh in s.shapes if sh.name.startswith("lc@")), "?")
        kinds.append(kind)
        title = next((sh.text_frame.text for sh in s.shapes if sh.name == "lc:title" and sh.has_text_frame), None)
        if kind not in ("cover", "section", "end", "statement", "quote", "?") and not (title or "").strip():
            issues.append(f"{i}번: 제목이 비었습니다")
        elif kind not in ("cover", "section", "end", "statement", "quote", "agenda", "?") and _topic_title(title):
            issues.append(f"{i}번: 제목 '{title}' 이 주제형 — '무엇이 어떻다' 결론 문장으로 바꾸세요")
        chars = 0
        for sh in s.shapes:
            if not sh.has_text_frame:
                continue
            tf = sh.text_frame; txt = tf.text
            if sh.name.startswith("lc@"):
                continue
            chars += len(txt)
            if "(이미지 없음" in txt:
                issues.append(f"{i}번: 이미지 파일을 찾지 못했습니다")
            sizes = [r.font.size.pt for p in tf.paragraphs for r in p.runs if r.font.size]
            if not sizes or not txt.strip():
                continue
            size = max(set(sizes), key=sizes.count)
            need = sum(_lines(p.text, size, sh.width / 12700.0 - 14) * size * 1.2 + size * 0.3 for p in tf.paragraphs)
            if need > sh.height / 12700.0 * 1.15 + 6:
                issues.append(f"{i}번: 글자가 상자를 넘칩니다 (\"{txt.strip()[:18]}…\") — 문장을 줄이세요")
        if chars > 420:
            issues.append(f"{i}번: 글자 {chars}자로 너무 빽빽합니다 — 슬라이드를 나누거나 요약하세요")
    run = 1
    for a, b in zip(kinds, kinds[1:]):
        run = run + 1 if a == b and a in ("bullets",) else 1
        if run == 3:
            issues.append("bullets 슬라이드가 3장 이상 연속 — 일부를 cards/process/stats/chart/table 로 바꾸세요")
    n = len(prs.slides)
    if n >= 8 and kinds.count("section") == 1:
        issues.append("섹션 슬라이드가 1장뿐 — 목차 항목마다 section 을 넣어 흐름을 나누세요")
    head = f"슬라이드 {n}장 · 레이아웃: " + ", ".join(kinds)
    if not any(k in ("chart", "stats", "table") for k in kinds) and n >= 6:
        issues.append("숫자를 보여주는 슬라이드(chart/stats/table)가 하나도 없습니다 — 데이터가 있으면 넣으세요")
    return head + ("\n문제:\n- " + "\n- ".join(dict.fromkeys(issues)) if issues else "\n자동 점검: 문제 없음")


def check_pdf(path):
    """PDF 쪽수와 쪽별 글자 수를 보고 빈 쪽·거의 빈 쪽을 찾는다."""
    from pypdf import PdfReader
    r = PdfReader(path); issues = []
    lens = [len((p.extract_text() or "").strip()) for p in r.pages]
    for i, L in enumerate(lens, 1):
        if L < 60 and not (i == 1 and len(lens) > 1):
            issues.append(f"{i}쪽이 거의 비어 있습니다({L}자) — 쪽 나눔/큰 이미지 확인")
    head = f"{len(lens)}쪽 · 쪽별 글자 수 {lens}"
    return head + ("\n문제:\n- " + "\n- ".join(issues) if issues else "\n자동 점검: 문제 없음")


def preview_pptx(path, out_dir=None, size=1280):
    """PPT 각 슬라이드를 PNG로 렌더링한다 (macOS Quick Look 사용). PNG 경로 목록을 돌려준다."""
    import subprocess, tempfile, shutil
    from pptx import Presentation
    out_dir = out_dir or os.path.join(os.path.dirname(os.path.abspath(path)), "_preview_" + os.path.splitext(os.path.basename(path))[0])
    os.makedirs(out_dir, exist_ok=True)
    n = len(Presentation(path).slides); tmp = tempfile.mkdtemp(); outs = []
    try:
        for i in range(n):
            p = Presentation(path); ids = p.slides._sldIdLst
            for j, sid in reversed(list(enumerate(list(ids)))):
                if j != i:
                    ids.remove(sid)
            f = os.path.join(tmp, f"slide{i + 1:02d}.pptx"); p.save(f)
            try:
                subprocess.run(["qlmanage", "-t", "-s", str(size), "-o", tmp, f], capture_output=True, timeout=25)
            except subprocess.TimeoutExpired:
                continue
            png = f + ".png"
            if os.path.exists(png):
                dst = os.path.join(out_dir, f"slide{i + 1:02d}.png"); shutil.move(png, dst); outs.append(dst)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return outs


def title_targets(path):
    """주제형 제목인 슬라이드와 그 내용 텍스트: [(번호, 제목, 내용)]"""
    from pptx import Presentation
    out = []
    for i, s in enumerate(Presentation(path).slides, 1):
        kind = next((sh.name[3:] for sh in s.shapes if sh.name.startswith("lc@")), "?")
        if kind in ("cover", "section", "end", "statement", "quote", "agenda", "?"):
            continue
        t = next((sh for sh in s.shapes if sh.name == "lc:title" and sh.has_text_frame), None)
        if t is None or not _topic_title(t.text_frame.text):
            continue
        body = []
        for sh in s.shapes:
            if sh is t:
                continue
            if sh.has_text_frame and sh.text_frame.text.strip():
                body.append(sh.text_frame.text.strip().replace("\n", " / "))
            elif getattr(sh, "has_table", False) and sh.has_table:
                body.append(" | ".join(c.text for r in sh.table.rows for c in r.cells))
            elif getattr(sh, "has_chart", False) and sh.has_chart:
                ch = sh.chart
                try:
                    cats = list(ch.plots[0].categories)
                    for ser in ch.plots[0].series:
                        body.append(f"차트 {ser.name}: " + ", ".join(f"{c}={v}" for c, v in zip(cats, ser.values)))
                except Exception:
                    pass
        out.append((i, t.text_frame.text.strip(), " · ".join(body)[:400]))
    return out


def apply_titles(path, mapping):
    """{슬라이드 번호: 새 제목} 을 제목 상자에 반영한다 (서식 유지). 바꾼 개수를 돌려준다."""
    from pptx import Presentation
    from pptx.util import Pt
    prs = Presentation(path); n = 0
    for i, s in enumerate(prs.slides, 1):
        new = mapping.get(i) or mapping.get(str(i))
        if not new:
            continue
        new = _strip_md(str(new)).strip().strip('"')[:60]
        t = next((sh for sh in s.shapes if sh.name == "lc:title" and sh.has_text_frame), None)
        if t is None or not new:
            continue
        p = t.text_frame.paragraphs[0]
        if not p.runs:
            continue
        p.runs[0].text = new
        for r in p.runs[1:]:
            r._r.getparent().remove(r._r)
        size = 30 if len(new) <= 26 else 26 if len(new) <= 36 else 23
        p.runs[0].font.size = Pt(size)
        n += 1
    prs.save(path)
    return n
