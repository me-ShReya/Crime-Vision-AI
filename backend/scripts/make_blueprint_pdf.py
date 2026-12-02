"""Render BLUEPRINT.md into a print-ready PDF with ReportLab.

A deliberately small Markdown subset converter: headings, paragraphs, bullet
and numbered lists, pipe tables, fenced code, blockquotes and rules. It exists
so the PDF edition can be regenerated whenever the authoritative Markdown
changes, without adding an HTML/PDF dependency.

    backend\\.venv\\Scripts\\python.exe backend\\scripts\\make_blueprint_pdf.py
"""

from __future__ import annotations

import html
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "BLUEPRINT.md"
OUTPUT = ROOT / "Crime-Vision-AI-Blueprint-v2.0.pdf"

INLINE_CODE = re.compile(r"`([^`]+)`")
BOLD = re.compile(r"\*\*([^*]+)\*\*")
ITALIC = re.compile(r"(?<!\*)\*([^*]+)\*(?!\*)")


def inline(text: str) -> str:
    """Markdown inline syntax -> the XML subset ReportLab Paragraph accepts."""
    text = html.escape(text, quote=False)
    text = INLINE_CODE.sub(r'<font face="Courier" size="8">\1</font>', text)
    text = BOLD.sub(r"<b>\1</b>", text)
    text = ITALIC.sub(r"<i>\1</i>", text)
    return text


def build() -> int:
    if not SOURCE.exists():
        raise FileNotFoundError(SOURCE)

    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        BaseDocTemplate,
        Frame,
        KeepTogether,
        ListFlowable,
        ListItem,
        PageTemplate,
        Paragraph,
        Preformatted,
        Spacer,
        Table,
        TableStyle,
    )

    base = getSampleStyleSheet()
    styles = {
        1: ParagraphStyle("h1", parent=base["Heading1"], fontSize=19, leading=23,
                          spaceBefore=4, spaceAfter=10, textColor=colors.HexColor("#0f172a")),
        2: ParagraphStyle("h2", parent=base["Heading2"], fontSize=14, leading=18,
                          spaceBefore=14, spaceAfter=6, textColor=colors.HexColor("#0f172a")),
        3: ParagraphStyle("h3", parent=base["Heading3"], fontSize=11.3, leading=14.5,
                          spaceBefore=10, spaceAfter=4, textColor=colors.HexColor("#1e293b")),
        4: ParagraphStyle("h4", parent=base["Heading4"], fontSize=9.6, leading=12.5,
                          spaceBefore=8, spaceAfter=3),
    }
    body = ParagraphStyle("body", parent=base["BodyText"], fontSize=9, leading=12.6,
                          alignment=TA_LEFT, spaceAfter=5)
    bullet = ParagraphStyle("bullet", parent=body, spaceAfter=2)
    quote = ParagraphStyle("quote", parent=body, leftIndent=10,
                           textColor=colors.HexColor("#475569"), fontName="Helvetica-Oblique")
    code_style = ParagraphStyle("code", parent=body, fontName="Courier", fontSize=7.4,
                                leading=9.4, backColor=colors.HexColor("#f1f5f9"),
                                borderPadding=4, leftIndent=4, rightIndent=4, spaceAfter=6)

    lines = SOURCE.read_text(encoding="utf-8").splitlines()
    story: list = []
    i = 0
    total = len(lines)

    while i < total:
        raw = lines[i]
        line = raw.strip()

        if not line:
            i += 1
            continue

        if line.startswith("```"):
            i += 1
            block: list[str] = []
            while i < total and not lines[i].strip().startswith("```"):
                block.append(lines[i])
                i += 1
            i += 1
            story.append(Preformatted("\n".join(block), code_style))
            continue

        heading = re.match(r"^(#{1,4})\s+(.*)$", line)
        if heading:
            level = len(heading.group(1))
            story.append(Paragraph(inline(heading.group(2)), styles[level]))
            i += 1
            continue

        if line.startswith("|") and i + 1 < total and re.match(r"^\s*\|?[\s:\-|]+\|", lines[i + 1]):
            header = [c.strip() for c in line.strip("|").split("|")]
            i += 2
            rows: list[list[str]] = []
            while i < total and lines[i].strip().startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            data = [[Paragraph(inline(c), ParagraphStyle("cell", parent=body, fontSize=7.8,
                                                           leading=10, spaceAfter=0)) for c in header]]
            for row in rows:
                data.append([Paragraph(inline(c), ParagraphStyle("cellb", parent=body,
                                                                    fontSize=7.8, leading=10,
                                                                    spaceAfter=0)) for c in row])
            table = Table(data, repeatRows=1, hAlign="LEFT")
            table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#94a3b8")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]))
            story.append(KeepTogether(table))
            story.append(Spacer(1, 4))
            continue

        if re.match(r"^[-*]\s+", line) or re.match(r"^\d+\.\s+", line):
            items: list[str] = []
            ordered = bool(re.match(r"^\d+\.\s+", line))
            while i < total:
                text = lines[i].strip()
                matched = re.match(r"^(?:[-*]|\d+\.)\s+(.*)$", text)
                if not matched:
                    break
                items.append(matched.group(1))
                i += 1
            story.append(ListFlowable(
                [ListItem(Paragraph(inline(item), bullet), leftIndent=12) for item in items],
                bulletType="1" if ordered else "bullet",
                start="1" if ordered else None,
                leftIndent=14,
                bulletFontSize=8,
            ))
            story.append(Spacer(1, 3))
            continue

        if line.startswith(">"):
            quoted: list[str] = []
            while i < total and lines[i].strip().startswith(">"):
                quoted.append(lines[i].strip().lstrip(">").strip())
                i += 1
            story.append(Paragraph(inline(" ".join(quoted)), quote))
            continue

        if re.match(r"^-{3,}$", line):
            story.append(Spacer(1, 4))
            i += 1
            continue

        paragraph: list[str] = [line]
        i += 1
        while i < total:
            nxt = lines[i].strip()
            if (not nxt or nxt.startswith(("#", "```", "|", ">"))
                    or re.match(r"^[-*]\s+", nxt) or re.match(r"^\d+\.\s+", nxt)
                    or re.match(r"^-{3,}$", nxt)):
                break
            paragraph.append(nxt)
            i += 1
        story.append(Paragraph(inline(" ".join(paragraph)), body))

    doc = BaseDocTemplate(
        str(OUTPUT), pagesize=A4,
        leftMargin=18 * mm, rightMargin=18 * mm,
        topMargin=17 * mm, bottomMargin=17 * mm,
        title="Crime Vision AI — Blueprint v2.0",
        author="Crime Vision AI",
    )
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="body")

    def decorate(canvas, document):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(colors.HexColor("#64748b"))
        canvas.drawString(doc.leftMargin, 10 * mm, "Crime Vision AI — Blueprint v2.0")
        canvas.drawRightString(A4[0] - doc.rightMargin, 10 * mm, f"Page {document.page}")
        canvas.restoreState()

    doc.addPageTemplates([PageTemplate(id="all", frames=[frame], onPage=decorate)])
    doc.build(story)
    print(f"Wrote {OUTPUT} ({OUTPUT.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(build())
    except Exception as exc:  # noqa: BLE001 - give a readable build failure
        print(f"PDF build failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise
