#!/usr/bin/env python3
"""
Build a print-ready PDF from BLUEPRINT.md.

Pipeline: Markdown -> styled HTML -> headless Edge (Playwright) -> PDF,
with a separately rendered cover page merged in front so the cover is
unnumbered and the body starts at page 1.

Usage:  python scripts/build_blueprint_pdf.py
"""

from __future__ import annotations

import asyncio
import datetime as dt
import html
import re
import sys
from pathlib import Path

import markdown
from playwright.async_api import async_playwright
from pypdf import PdfReader, PdfWriter

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "BLUEPRINT.md"
BUILD = ROOT / "build"
OUT = ROOT / "Crime-Vision-AI-Blueprint-v2.0.pdf"

TITLE = "Crime Vision AI"
SUBTITLE = "Self-Hosted, CPU-Only Forensic Decision Support"
EDITION = "Evaluator-Friendly Architecture &amp; Implementation Blueprint"
VERSION = "Version 2.0 - Explained Edition"
AUTHOR = "Crime Vision AI Project"

# --------------------------------------------------------------------------
# Styling
# --------------------------------------------------------------------------

BASE_CSS = """
* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; }
body {
  font-family: "Segoe UI", "Segoe UI Symbol", system-ui, -apple-system, sans-serif;
  font-size: 9.4pt;
  line-height: 1.5;
  color: #1f2933;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
p { margin: 0 0 7pt; orphans: 3; widows: 3; }
strong { color: #10243a; }
em { color: #334e68; }
a { color: #15304d; text-decoration: none; }

h1, h2, h3, h4 {
  font-family: "Segoe UI Semibold", "Segoe UI", system-ui, sans-serif;
  color: #10243a;
  break-after: avoid;
  page-break-after: avoid;
}
h1 { font-size: 19pt; margin: 0 0 10pt; }
h2 {
  font-size: 13.5pt;
  margin: 20pt 0 8pt;
  padding-bottom: 3pt;
  border-bottom: 1.6pt solid #15304d;
}
h3 { font-size: 10.8pt; margin: 13pt 0 5pt; color: #1d3f63; }
h4 { font-size: 9.6pt; margin: 10pt 0 4pt; }

ul, ol { margin: 0 0 8pt; padding-left: 16pt; }
li { margin: 0 0 2.6pt; }
li > ul, li > ol { margin-top: 2pt; margin-bottom: 2pt; }

hr {
  border: 0;
  border-top: 0.6pt solid #d7dee6;
  margin: 14pt 0;
}

blockquote {
  margin: 9pt 0;
  padding: 7pt 10pt;
  background: #fbf7f2;
  border-left: 3pt solid #b5651d;
  color: #4a3a2a;
  font-size: 9pt;
  break-inside: avoid;
}
blockquote p:last-child { margin-bottom: 0; }

code {
  font-family: "Cascadia Mono", Consolas, "Courier New", monospace;
  font-size: 0.88em;
  background: #eef2f6;
  padding: 0.6pt 2.4pt;
  border-radius: 2pt;
  color: #12324f;
}
pre {
  background: #f6f8fa;
  border: 0.6pt solid #dde3ea;
  border-left: 3pt solid #b5651d;
  border-radius: 2pt;
  padding: 7pt 9pt;
  margin: 8pt 0 11pt;
  font-size: 7.5pt;
  line-height: 1.36;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  break-inside: auto;
}
pre code {
  background: none;
  padding: 0;
  font-size: 1em;
  color: #1b2b3a;
}
pre.keep { break-inside: avoid; page-break-inside: avoid; }

table {
  width: 100%;
  border-collapse: collapse;
  margin: 8pt 0 13pt;
  font-size: 8.3pt;
  line-height: 1.38;
}
thead { display: table-header-group; }
th {
  background: #15304d;
  color: #ffffff;
  text-align: left;
  font-weight: 600;
  padding: 4.5pt 5.5pt;
  border: 0.5pt solid #15304d;
  vertical-align: bottom;
}
td {
  padding: 4pt 5.5pt;
  border: 0.5pt solid #dfe6ed;
  vertical-align: top;
  overflow-wrap: anywhere;
}
tbody tr:nth-child(even) { background: #f7f9fb; }
tbody tr { break-inside: avoid; page-break-inside: avoid; }

/* Schedule-style tables: keep the narrow leading column on one line */
table.compact-first th:first-child,
table.compact-first td:first-child {
  width: 1%;
  white-space: nowrap;
}

/* Contents page */
.toc-page { break-after: page; page-break-after: always; }
.toc-title {
  font-size: 17pt;
  margin: 0 0 4pt;
  padding-bottom: 4pt;
  border-bottom: 1.6pt solid #15304d;
}
.toc-note { font-size: 8.6pt; color: #627d98; margin: 0 0 12pt; }
.toc ul { list-style: none; padding-left: 0; margin: 0; }
.toc li {
  margin: 0;
  padding: 3.6pt 0;
  border-bottom: 0.5pt dotted #d7dee6;
  font-size: 9.2pt;
}
.toc a { color: #1d3f63; }

.toc-row {
  display: flex;
  align-items: baseline;
  padding: 3.8pt 0;
  border-bottom: 0.5pt dotted #d7dee6;
  font-size: 9.2pt;
}
.toc-label { flex: 0 1 auto; }
.toc-label a { color: #1d3f63; }
.toc-leader {
  flex: 1 1 auto;
  border-bottom: 0.5pt dotted #c9d4df;
  margin: 0 5pt 2.4pt;
  min-width: 12mm;
}
.toc-num {
  flex: 0 0 auto;
  color: #486581;
  font-variant-numeric: tabular-nums;
  font-size: 8.8pt;
}
"""

COVER_CSS = """
@page { size: A4; }
html, body { margin: 0; padding: 0; }
body {
  font-family: "Segoe UI", "Segoe UI Symbol", system-ui, sans-serif;
  color: #1f2933;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
.cover {
  height: 247mm;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
}
.eyebrow {
  font-size: 8.4pt;
  letter-spacing: 2.6pt;
  text-transform: uppercase;
  color: #627d98;
  font-weight: 600;
}
.rule {
  height: 3pt;
  background: #b5651d;
  width: 34mm;
  margin: 7pt 0 0;
}
h1 {
  font-family: "Segoe UI Semibold", "Segoe UI", sans-serif;
  font-size: 40pt;
  line-height: 1.02;
  color: #10243a;
  margin: 0 0 6pt;
  letter-spacing: -0.8pt;
}
.subtitle {
  font-size: 16.5pt;
  color: #334e68;
  margin: 0 0 16pt;
  font-weight: 400;
}
.edition {
  font-size: 10.5pt;
  color: #486581;
  margin: 0 0 4pt;
}
.version {
  display: inline-block;
  font-size: 9pt;
  font-weight: 600;
  letter-spacing: 1.2pt;
  text-transform: uppercase;
  color: #ffffff;
  background: #15304d;
  padding: 3pt 8pt;
  margin-top: 6pt;
}
.meta { width: 100%; border-collapse: collapse; margin-top: 20pt; }
.meta th {
  text-align: left;
  font-size: 8.4pt;
  color: #627d98;
  font-weight: 600;
  padding: 5pt 10pt 5pt 0;
  border-top: 0.5pt solid #d7dee6;
  width: 34mm;
  vertical-align: top;
}
.meta td {
  font-size: 8.8pt;
  color: #243b53;
  padding: 5pt 0;
  border-top: 0.5pt solid #d7dee6;
  vertical-align: top;
}
.disclaimer {
  background: #fbf7f2;
  border-left: 3pt solid #b5651d;
  padding: 8pt 11pt;
  font-size: 8.4pt;
  line-height: 1.45;
  color: #4a3a2a;
}
.disclaimer b { color: #7a3f10; }
.generated {
  font-size: 8pt;
  color: #829ab1;
  margin-top: 9pt;
}
"""

FOOTER = """
<table style="width:100%;border:0;font-size:7.6px;color:#829ab1;
              font-family:Segoe UI,Arial,sans-serif;padding:0 15mm;">
  <tr>
    <td style="text-align:left;border:0;">Crime Vision AI &mdash; Explained Blueprint v2.0</td>
    <td style="text-align:right;border:0;">Page <span class="pageNumber"></span> of <span class="totalPages"></span></td>
  </tr>
</table>
"""


# --------------------------------------------------------------------------
# Parsing
# --------------------------------------------------------------------------

def parse_source(text: str) -> tuple[dict[str, str], str, str]:
    """Split the document into front-matter metadata and body markdown."""
    lines = text.splitlines()
    if not lines or not lines[0].startswith("# "):
        sys.exit("BLUEPRINT.md must start with an H1 title.")

    try:
        fence = next(i for i, line in enumerate(lines) if line.strip() == "---")
    except StopIteration:
        sys.exit("Could not find the front-matter separator (---).")

    front = lines[1:fence]
    body = "\n".join(lines[fence + 1:])

    meta: dict[str, str] = {}
    for line in front:
        if not line.startswith("|") or "---" in line:
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 2 and cells[0]:
            key = re.sub(r"\*\*", "", cells[0]).strip()
            val = re.sub(r"\*\*(.+?)\*\*", r"\1", cells[1])
            val = re.sub(r"\*(.+?)\*", r"\1", val)
            if key:
                meta[key] = val.strip()

    return meta, body


def build_cover(meta: dict[str, str]) -> str:
    order = ["Audience", "Supersedes", "Constraints", "Status", "Guiding principle"]
    rows = []
    for key in order:
        if key in meta:
            rows.append(
                f"<tr><th>{html.escape(key)}</th>"
                f"<td>{html.escape(meta[key])}</td></tr>"
            )
    rows.append(
        "<tr><th>Edition note</th><td>Documents the implemented system, not the original plan</td></tr>"
    )
    today = dt.date.today().strftime("%d %B %Y")
    rows.append(f"<tr><th>Generated</th><td>{today}</td></tr>")

    return f"""
<div class="cover">
  <div>
    <div class="eyebrow">Project Architecture &amp; Execution Blueprint</div>
    <div class="rule"></div>
  </div>

  <div>
    <h1>{TITLE}</h1>
    <div class="subtitle">{SUBTITLE}</div>
    <div class="edition">{EDITION}</div>
    <div class="version">{VERSION}</div>
    <table class="meta">{''.join(rows)}</table>
  </div>

  <div>
    <div class="disclaimer">
      <b>Decision-support prototype.</b> All analytical outputs are investigative
      leads requiring human examiner verification. Not a verdict, not an
      identification, and not for operational forensic use. Demonstration data is
      synthetic; no real biometric or genetic material is processed.
    </div>
    <div class="generated">
      CPU-only &middot; self-hosted models &middot; hash-first chain of custody &middot;
      11 registered analysis modules &middot; Docker Compose scale-out
    </div>
  </div>
</div>
"""


def postprocess_html(body_html: str) -> str:
    """Tag tables with a short leading column and short code blocks to keep intact."""

    def replace_table(match: re.Match[str]) -> str:
        table = match.group(0)
        header = re.search(r"<th[^>]*>(.*?)</th>", table, re.S)
        if not header:
            return table
        label = re.sub(r"<[^>]+>", "", header.group(1)).strip()
        if label in {"Block", "#"}:
            return table.replace("<table>", "<table class='compact-first'>", 1)
        return table

    def replace_pre(match: re.Match[str]) -> str:
        block = match.group(0)
        if block.count("\n") <= 22:
            return block.replace("<pre>", "<pre class='keep'>", 1)
        return block

    body_html = re.sub(r"<table>.*?</table>", replace_table, body_html, flags=re.S)
    body_html = re.sub(r"<pre>.*?</pre>", replace_pre, body_html, flags=re.S)
    return body_html


def build_body_html(
    body_md: str, toc_pages: dict[str, int] | None = None
) -> tuple[str, list[dict[str, str]]]:
    body_md = body_md.replace("- [ ] ", "- \u2610 ").replace("- [x] ", "- \u2611 ")

    md = markdown.Markdown(
        extensions=[
            "tables",
            "fenced_code",
            "toc",
            "sane_lists",
            "attr_list",
            "md_in_html",
        ],
        extension_configs={
            "toc": {"toc_depth": "2-2", "permalink": False},
        },
    )
    body_html = md.convert(body_md)
    body_html = postprocess_html(body_html)

    headings: list[dict[str, str]] = []
    rows: list[str] = []
    for token in md.toc_tokens:
        if token["level"] != 2:
            continue
        name = html.unescape(token["name"])
        number = re.match(r"^(\d+)\.", name)
        key = f"{number.group(1)}." if number else name.split(" ")[0] + " " + name.split(" ")[1]
        headings.append({"id": token["id"], "name": name, "key": key})

        page = toc_pages.get(token["id"]) if toc_pages else None
        page_text = str(page) if page else ""
        rows.append(
            "<div class='toc-row'>"
            f"<span class='toc-label'><a href='#{token['id']}'>{html.escape(name)}</a></span>"
            "<span class='toc-leader'></span>"
            f"<span class='toc-num'>{page_text}</span>"
            "</div>"
        )

    toc_html = "<div class='toc'>" + "".join(rows) + "</div>"
    return body_html, headings, toc_html


def find_heading_pages(pdf_path: Path, headings: list[dict[str, str]]) -> dict[str, int]:
    """Locate each H2 in the rendered body PDF by matching large-font lines."""
    import pymupdf

    doc = pymupdf.open(str(pdf_path))
    found: dict[str, int] = {}
    remaining = {h["id"]: h["key"] for h in headings}

    for index in range(1, doc.page_count):  # page 0 is the contents page
        for block in doc[index].get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                spans = line.get("spans", [])
                if not spans:
                    continue
                if max(s.get("size", 0) for s in spans) < 12:
                    continue
                text = "".join(s["text"] for s in spans).strip()
                for heading_id, key in list(remaining.items()):
                    if text.startswith(key):
                        found[heading_id] = index + 1  # printed page number
                        remaining.pop(heading_id)

    doc.close()
    return found


# --------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------

async def render_pdf(html_path: Path, pdf_path: Path, with_footer: bool) -> None:
    async with async_playwright() as p:
        last_error: Exception | None = None
        browser = None
        for channel in ("msedge", "chrome"):
            try:
                browser = await p.chromium.launch(channel=channel)
                break
            except Exception as exc:  # noqa: BLE001 - fallback chain
                last_error = exc
        if browser is None:
            raise RuntimeError(f"No Chromium-based browser available: {last_error}")

        page = await browser.new_page()
        await page.goto(html_path.as_uri(), wait_until="load")
        await page.emulate_media(media="print")

        options = {
            "path": str(pdf_path),
            "format": "A4",
            "print_background": True,
            "margin": {
                "top": "17mm",
                "bottom": "20mm" if with_footer else "17mm",
                "left": "15mm",
                "right": "15mm",
            },
        }
        if with_footer:
            options["display_header_footer"] = True
            options["header_template"] = "<div></div>"
            options["footer_template"] = FOOTER
        else:
            options["display_header_footer"] = False

        await page.pdf(**options)
        await browser.close()


def wrap_body(toc_html: str, body_html: str) -> str:
    return (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        f"<title>{TITLE} — Blueprint v2.0</title><style>{BASE_CSS}</style></head><body>"
        "<div class='toc-page'>"
        "<h1 class='toc-title'>Contents</h1>"
        "<p class='toc-note'>Section numbers are stable and referenced throughout the document.</p>"
        f"{toc_html}"
        "</div>"
        f"{body_html}"
        "</body></html>"
    )


async def main() -> None:
    if not SRC.exists():
        sys.exit(f"Missing source document: {SRC}")

    BUILD.mkdir(exist_ok=True)
    meta, body_md = parse_source(SRC.read_text(encoding="utf-8"))

    cover_html = (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        f"<title>{TITLE} — Cover</title><style>{COVER_CSS}</style></head>"
        f"<body>{build_cover(meta)}</body></html>"
    )

    cover_path = BUILD / "cover.html"
    body_path = BUILD / "body.html"
    cover_pdf = BUILD / "cover.pdf"
    body_pdf = BUILD / "body.pdf"

    cover_path.write_text(cover_html, encoding="utf-8")

    print("Rendering cover ...")
    await render_pdf(cover_path, cover_pdf, with_footer=False)

    print("Pass 1/2: body layout ...")
    body_html, headings, toc_html = build_body_html(body_md)
    body_path.write_text(wrap_body(toc_html, body_html), encoding="utf-8")
    await render_pdf(body_path, body_pdf, with_footer=True)
    first_pass_pages = len(PdfReader(str(body_pdf)).pages)

    print("Locating headings ...")
    toc_pages = find_heading_pages(body_pdf, headings)
    missing = [h["name"] for h in headings if h["id"] not in toc_pages]
    if missing:
        print(f"  warning: {len(missing)} heading(s) not located: {missing}")
    else:
        print(f"  {len(toc_pages)}/{len(headings)} headings located")

    print("Pass 2/2: body with page numbers ...")
    body_html, _, toc_html = build_body_html(body_md, toc_pages)
    body_path.write_text(wrap_body(toc_html, body_html), encoding="utf-8")
    await render_pdf(body_path, body_pdf, with_footer=True)
    second_pass_pages = len(PdfReader(str(body_pdf)).pages)
    if second_pass_pages != first_pass_pages:
        print(
            f"  warning: pagination shifted ({first_pass_pages} -> {second_pass_pages}); "
            "contents numbers may be off"
        )

    print("Merging ...")
    writer = PdfWriter()
    writer.append(str(cover_pdf))
    writer.append(str(body_pdf))
    try:
        writer.add_metadata(
            {
                "/Title": f"{TITLE} — Evaluator-Friendly Architecture Blueprint v2.0",
                "/Author": AUTHOR,
                "/Subject": "Self-hosted CPU-only forensic decision-support system; architecture and implementation guide",
                "/Keywords": (
                    "forensic AI, chain of custody, face recognition, "
                    "image forensics, audio forensics, DNA phenotyping, MVP"
                ),
                "/Creator": "Crime Vision AI build pipeline",
            }
        )
    except Exception as exc:  # noqa: BLE001 - metadata is non-critical
        print(f"  metadata warning: {exc}")

    with OUT.open("wb") as handle:
        writer.write(handle)

    size_kb = OUT.stat().st_size / 1024
    print(f"\nWrote {OUT.name}")
    print(f"  {len(writer.pages)} pages, {size_kb:,.0f} KB")


if __name__ == "__main__":
    asyncio.run(main())
