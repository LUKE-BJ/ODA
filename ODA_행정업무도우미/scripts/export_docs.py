"""검토 자료를 hwpx · json · pdf로 내보낸다.

사용(코드): from export_docs import build; build(rid_or_None, fmt, out_path, title)
- rid가 None이면 모든 수요의 '개요 표'만 담은 한 장짜리 자료.
- rid가 있으면: 개요 표 → 브리프(05) → 카드(01) → 유사·동일사례(02) → 동향(03) → 영향(04).
"""
import csv
import json
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from overview import FIELDS, get_overview  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "work"
ORDER = [("05_brief.md", "검토 브리프"), ("01_card.md", "수요 카드"), ("02_similar.md", "유사·동일사례"),
         ("03_trend.md", "동향조사"), ("04_impact.md", "영향력 분석(OECD DAC)")]


def read(p: Path) -> str:
    return p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""


def read_list():
    p = ROOT / "input" / "수요목록.csv"
    if not p.exists():
        return []
    with p.open(encoding="utf-8-sig", newline="") as f:
        return [r for r in csv.DictReader(f) if (r.get("ID") or "").strip()]


def clean(t: str) -> str:
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", t)
    t = re.sub(r"`([^`]*)`", r"\1", t)
    return t.replace("<br>", " ").replace("&nbsp;", " ").strip()


def parse_md(text: str):
    """간단한 마크다운 → 블록. ('h', n, txt) ('p', txt) ('li', txt) ('table', rows) ('quote', txt)"""
    blocks, lines, i = [], text.splitlines(), 0
    while i < len(lines):
        s = lines[i].strip()
        if not s or s == "---" or s.startswith("<!--"):
            i += 1
        elif s.startswith("#"):
            n = len(s) - len(s.lstrip("#"))
            blocks.append(("h", n, clean(s[n:])))
            i += 1
        elif s.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                if not re.match(r"^\s*\|[\s\-:|]+\|\s*$", lines[i]):
                    rows.append([clean(c) for c in lines[i].strip().strip("|").split("|")])
                i += 1
            if rows:
                w = max(len(r) for r in rows)
                blocks.append(("table", [r + [""] * (w - len(r)) for r in rows]))
        elif s.startswith(">"):
            blocks.append(("quote", clean(s.lstrip("> "))))
            i += 1
        elif re.match(r"^(-|\*|\d+\.)\s+", s):
            blocks.append(("li", clean(s)))
            i += 1
        elif s.startswith("```"):
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                i += 1
            i += 1
        else:
            blocks.append(("p", clean(s)))
            i += 1
    return blocks


def gather(rid, ids=None):
    if rid is None:
        rows = []
        for r in read_list():
            if ids is not None and r["ID"].strip() not in ids:
                continue
            ov = get_overview(read(WORK / r["ID"].strip() / "01_card.md"))
            rows.append({"ID": r["ID"].strip(), **ov})
        return {"kind": "overview", "created": datetime.now().strftime("%Y-%m-%d %H:%M"), "overview_all": rows}
    if rid.startswith("I-"):
        d = ROOT / "ideas" / rid
        memo = read(d / "idea.md").split("## 메모", 1)[-1].strip()
        docs = [{"file": n, "title": t, "markdown": read(d / n)} for n, t in (("note.md", "아이디어 정리 · 관련 자료"), ("idea.md", "원문 메모")) if (d / n).exists()]
        return {"kind": "idea", "id": rid, "created": datetime.now().strftime("%Y-%m-%d %H:%M"),
                "memo": memo, "documents": docs,
                "sources": sorted(p.name for p in (d / "sources").glob("*")) if (d / "sources").is_dir() else []}
    d = WORK / rid
    ov = get_overview(read(d / "01_card.md"))
    docs = [{"file": n, "title": t, "markdown": read(d / n)} for n, t in ORDER if (d / n).exists()]
    gates = [{"file": g.name, "text": read(g)} for g in sorted((d / "gates").glob("*.md"))] if (d / "gates").is_dir() else []
    return {"kind": "demand", "id": rid, "created": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "overview": ov, "documents": docs, "gates": gates,
            "sources": sorted(p.name for p in (d / "sources").glob("*")) if (d / "sources").is_dir() else []}


def overview_table_blocks(g):
    if g["kind"] == "idea":
        return [("p", "메모: " + " ".join(g["memo"].split()))]
    if g["kind"] == "overview":
        rows = [["수요"] + FIELDS] + [[r["ID"]] + [r[f] for f in FIELDS] for r in g["overview_all"]]
        return [("table", rows)]
    return [("table", [["항목", "내용"]] + [[f, g["overview"][f]] for f in FIELDS])]


def blocks_of(g, title):
    b = [("title", title), ("p", f"만든 날: {g['created']} · 사실관계 확인 · 검토용 참고 자료집 — 중복 판정 · 중요도 · 순위는 담지 않음")]
    b.append(("h", 1, "개요"))
    b += overview_table_blocks(g)
    if g["kind"] in ("demand", "idea"):
        for doc in g["documents"]:
            b.append(("pagebreak",))
            b.append(("h", 1, doc["title"]))
            for blk in parse_md(doc["markdown"]):
                if blk[0] == "h" and blk[1] == 1:
                    continue
                if blk[0] == "h":
                    blk = ("h", min(blk[1], 3), blk[2])
                b.append(blk)
    return b


def build_json(g, out):
    for doc in g.get("documents", []):
        doc["blocks"] = [{"type": x[0], "level": x[1] if x[0] == "h" else None,
                          "text": x[-1] if x[0] != "table" else None,
                          "rows": x[1] if x[0] == "table" else None} for x in parse_md(doc["markdown"])]
    Path(out).write_text(json.dumps(g, ensure_ascii=False, indent=2), encoding="utf-8")


def build_pdf(g, out, title):
    from xml.sax.saxutils import escape

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    fd = Path("C:/Windows/Fonts")
    pdfmetrics.registerFont(TTFont("K", str(fd / "malgun.ttf")))
    pdfmetrics.registerFont(TTFont("KB", str(fd / "malgunbd.ttf")))
    navy = colors.HexColor("#053e84")
    page = landscape(A4) if g["kind"] == "overview" else A4
    st = {
        "title": ParagraphStyle("t", fontName="KB", fontSize=18, leading=24, textColor=navy, spaceAfter=6),
        "h1": ParagraphStyle("h1", fontName="KB", fontSize=14, leading=19, textColor=navy, spaceBefore=10, spaceAfter=5),
        "h2": ParagraphStyle("h2", fontName="KB", fontSize=11.5, leading=16, spaceBefore=8, spaceAfter=3),
        "h3": ParagraphStyle("h3", fontName="KB", fontSize=10.5, leading=14, spaceBefore=6, spaceAfter=2),
        "p": ParagraphStyle("p", fontName="K", fontSize=9.5, leading=14, spaceAfter=3),
        "li": ParagraphStyle("li", fontName="K", fontSize=9.5, leading=14, leftIndent=10, spaceAfter=2),
        "td": ParagraphStyle("td", fontName="K", fontSize=8.3, leading=11.2),
        "th": ParagraphStyle("th", fontName="KB", fontSize=8.3, leading=11.2),
    }
    W = page[0] - 30 * mm
    story = []
    for blk in blocks_of(g, title):
        k = blk[0]
        if k == "title":
            story.append(Paragraph(escape(blk[1]), st["title"]))
        elif k == "h":
            story.append(Paragraph(escape(blk[2]), st["h" + str(min(blk[1], 3))]))
        elif k in ("p", "quote"):
            story.append(Paragraph(escape(blk[1]), st["p"]))
        elif k == "li":
            story.append(Paragraph(escape(blk[1]), st["li"]))
        elif k == "pagebreak":
            story.append(PageBreak())
        elif k == "table":
            rows = blk[1]
            n = len(rows[0])
            lens = [max(5, min(60, max(len(r[c]) for r in rows))) for c in range(n)]
            cw = [W * x / sum(lens) for x in lens]
            data = [[Paragraph(escape(c), st["th" if ri == 0 else "td"]) for c in r] for ri, r in enumerate(rows)]
            t = Table(data, colWidths=cw, repeatRows=1)
            t.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eef7")),
                ("LINEABOVE", (0, 0), (-1, 0), 1.5, navy),
                ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#b8c0cc")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]))
            story += [t, Spacer(1, 6)]

    def foot(c, d):
        c.setFont("K", 8)
        c.setFillColor(colors.grey)
        c.drawRightString(page[0] - 15 * mm, 8 * mm, f"{title} · {d.page}")

    SimpleDocTemplate(str(out), pagesize=page, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm,
                      bottomMargin=16 * mm, title=title).build(story, onFirstPage=foot, onLaterPages=foot)


def build_hwpx(g, out, title):
    from hwpx import HwpxDocument
    doc = HwpxDocument.new()
    try:
        doc.set_page_setup(paper_size="A4", margins_mm={"left": 20, "right": 20, "top": 20, "bottom": 18})
    except Exception:
        pass
    sty = {
        "title": doc.ensure_run_style(bold=True, size=18, color="#053E84"),
        "h1": doc.ensure_run_style(bold=True, size=14, color="#053E84"),
        "h2": doc.ensure_run_style(bold=True, size=12),
        "h3": doc.ensure_run_style(bold=True, size=11),
        "p": doc.ensure_run_style(size=10),
    }
    for blk in blocks_of(g, title):
        k = blk[0]
        if k == "title":
            doc.add_paragraph(blk[1], char_pr_id_ref=sty["title"])
        elif k == "h":
            doc.add_paragraph(blk[2], char_pr_id_ref=sty["h" + str(min(blk[1], 3))])
        elif k in ("p", "quote", "li"):
            doc.add_paragraph(blk[1], char_pr_id_ref=sty["p"])
        elif k == "pagebreak":
            doc.add_paragraph("", char_pr_id_ref=sty["p"])
        elif k == "table":
            rows = blk[1]
            t = doc.add_table(len(rows), len(rows[0]), char_pr_id_ref=sty["p"])
            for ri, r in enumerate(rows):
                for ci, c in enumerate(r):
                    t.set_cell_text(ri, ci, c)
            try:
                for ci in range(len(rows[0])):
                    t.set_cell_shading(0, ci, "#E8EEF7")
            except Exception:
                pass
            doc.add_paragraph("", char_pr_id_ref=sty["p"])
    doc.save_to_path(str(out))


def build_md(g, title, out):
    NL = chr(10)
    parts = [f"# {title}", f"- 만든 날: {g['created']} · 사실관계 확인 · 검토용 참고 자료집"]
    if g["kind"] == "idea":
        parts += ["", "## 메모", "", g["memo"]]
    else:
        rows = overview_table_blocks(g)[0][1]
        parts += ["", "## 개요", "", "| " + " | ".join(rows[0]) + " |", "|" + "---|" * len(rows[0])]
        parts += ["| " + " | ".join(c.replace("|", "/") for c in r) + " |" for r in rows[1:]]
    for doc in g.get("documents", []):
        parts += ["", "---", "", f"<!-- {doc['title']} ({doc['file']}) -->", "", doc["markdown"]]
    Path(out).write_text(NL.join(parts), encoding="utf-8")


def build(rid, fmt, out, title=None, ids=None):
    g = gather(rid, ids)
    title = title or (f"{rid} 검토자료" if rid else "수요 개요 표")
    {"md": lambda: build_md(g, title, out), "json": lambda: build_json(g, out), "pdf": lambda: build_pdf(g, out, title),
     "hwpx": lambda: build_hwpx(g, out, title)}[fmt]()
    return Path(out)


if __name__ == "__main__":
    build(None if sys.argv[1] == "-" else sys.argv[1], sys.argv[2], sys.argv[3])
    print("saved", sys.argv[3])
