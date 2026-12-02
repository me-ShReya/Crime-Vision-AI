"""ReportLab dossier builder.

The PDF is the artefact an examiner would attach to a file, so it states its own
limitations on every page and repeats every SHA-256 it relies on. It is
hash-stamped, not digitally signed: the distinction is stated in the document.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

NAVY = colors.HexColor("#1f3a5f")
GREY = colors.HexColor("#5b6770")
LIGHT = colors.HexColor("#eef1f5")
AMBER = colors.HexColor("#b26a00")
RED = colors.HexColor("#a02020")

DISCLAIMER = (
    "Decision support only. Every output in this dossier is an investigative "
    "lead produced by automated analysis. It is not a forensic determination, "
    "not an identification, and must be reviewed by a qualified examiner before "
    "it informs any action."
)

MODULE_TITLES = {
    "image_verify": "Image verification",
    "face_match": "Facial comparison (1:1)",
    "identity_match": "Enrolled identity verification (1:1, demo)",
    "video_scan": "Surveillance video scan",
    "audio_scan": "Audio transcription and screening",
    "genetic_screen": "Genetic pigmentation screen",
    "scene_describe": "Scene description",
    "scene_3d": "Coarse 3D scene layout",
    "text_scan": "Pasted-text review",
    "forensic_timeline": "Forensic timeline",
    "evidence_fusion": "Multimodal evidence fusion",
}


def _styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle(
            "cv-title", parent=base["Title"], fontSize=20, leading=24,
            textColor=NAVY, alignment=TA_LEFT, spaceAfter=2,
        ),
        "subtitle": ParagraphStyle(
            "cv-subtitle", parent=base["Normal"], fontSize=10, leading=14,
            textColor=GREY,
        ),
        "h2": ParagraphStyle(
            "cv-h2", parent=base["Heading2"], fontSize=12.5, leading=16,
            textColor=NAVY, spaceBefore=10, spaceAfter=4,
        ),
        "h3": ParagraphStyle(
            "cv-h3", parent=base["Heading3"], fontSize=10.5, leading=14,
            textColor=NAVY, spaceBefore=6, spaceAfter=2,
        ),
        "body": ParagraphStyle(
            "cv-body", parent=base["BodyText"], fontSize=9, leading=12.5,
            textColor=colors.black,
        ),
        "small": ParagraphStyle(
            "cv-small", parent=base["BodyText"], fontSize=7.8, leading=10.5,
            textColor=GREY,
        ),
        "mono": ParagraphStyle(
            "cv-mono", parent=base["BodyText"], fontName="Courier",
            fontSize=7.2, leading=9.4,
        ),
        "disclaimer": ParagraphStyle(
            "cv-disclaimer", parent=base["BodyText"], fontSize=7.6, leading=10,
            textColor=AMBER,
        ),
    }


def _fmt_confidence(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.1f}%"


def _table(rows: list[list[Any]], widths: list[float], style: dict | None = None) -> Table:
    table = Table(rows, colWidths=widths, hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("TEXTCOLOR", (0, 0), (-1, -1), colors.black),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("LINEBELOW", (0, 0), (-1, -2), 0.25, colors.HexColor("#d5dbe2")),
                *(style or {}).get("commands", []),
            ]
        )
    )
    return table


def _kv(rows: list[tuple[str, str]], widths=(38 * mm, 118 * mm)) -> Table:
    data = [[Paragraph(k, _styles()["small"]), Paragraph(v, _styles()["body"])] for k, v in rows]
    return _table(data, list(widths))


def _footer(canvas, doc) -> None:
    canvas.saveState()
    width, _height = A4
    canvas.setStrokeColor(colors.HexColor("#d5dbe2"))
    canvas.setLineWidth(0.4)
    canvas.line(18 * mm, 16 * mm, width - 18 * mm, 16 * mm)
    canvas.setFont("Helvetica", 7)
    canvas.setFillColor(GREY)
    canvas.drawString(18 * mm, 11.5 * mm, "Crime Vision AI — decision support, not a forensic determination")
    canvas.drawRightString(width - 18 * mm, 11.5 * mm, f"Page {doc.page}")
    canvas.restoreState()


def _artifact_images(result: dict, vault: Path, styles, limit: int = 2) -> list:
    flow: list = []
    for artifact in result.get("artifacts", [])[:limit]:
        path = vault / artifact.get("path", "")
        if not path.exists() or path.suffix.lower() not in (".png", ".jpg", ".jpeg"):
            continue
        try:
            image = Image(str(path))
            ratio = image.imageHeight / max(image.imageWidth, 1)
            image.drawWidth = 78 * mm
            image.drawHeight = min(78 * mm * ratio, 90 * mm)
            flow.append(image)
            flow.append(Spacer(1, 3))
        except Exception:  # noqa: BLE001 - a missing thumbnail must not fail the report
            continue
    return flow


def _result_block(result: dict, vault: Path, styles) -> list:
    metrics = result.get("metrics", {})
    outputs = metrics.get("outputs", {})
    model = metrics.get("model", {})
    runtime = metrics.get("runtime", {})

    flow: list = [
        Paragraph(
            MODULE_TITLES.get(result.get("module_name", ""), result.get("module_name", "")),
            styles["h3"],
        )
    ]

    headline = result.get("prediction_label") or "NO LABEL"
    confidence = result.get("confidence")
    flow.append(
        _kv(
            [
                ("Finding", f"<b>{headline}</b>"),
                ("Confidence", _fmt_confidence(confidence)),
                ("Model", f"{model.get('name', 'unknown')} v{model.get('version', '?')}"),
                ("Provenance", model.get("provenance", "unknown")),
                ("Runtime", f"{runtime.get('device', 'cpu')} · {runtime.get('latency_ms', 0)} ms"),
                ("Review", result.get("review_status", "PENDING_REVIEW").replace("_", " ").title()),
            ]
        )
    )

    flow.append(Spacer(1, 3))
    flow.extend(_artifact_images(result, vault, styles))

    limitations = metrics.get("limitations") or []
    if limitations:
        flow.append(Paragraph("Limitations", styles["small"]))
        for line in limitations:
            flow.append(Paragraph(f"• {line}", styles["small"]))

    warnings = metrics.get("warnings") or []
    if warnings:
        flow.append(Paragraph("Warnings", styles["small"]))
        for line in warnings:
            flow.append(Paragraph(f"• {line}", styles["small"]))

    heavy_keys = {
        "timeline", "segments", "transcript", "face_scores", "events",
        "correlations", "objects", "captions", "assumptions",
    }
    summary = {
        key: value for key, value in outputs.items() if key not in heavy_keys
    }
    payload = json.dumps(summary, indent=1, default=str)
    if len(payload) > 1800:
        payload = payload[:1800] + "\n… truncated"
    flow.append(Paragraph("Measured output", styles["small"]))
    flow.append(Paragraph(payload.replace(" ", "&nbsp;").replace("\n", "<br/>"), styles["mono"]))

    if outputs.get("transcript"):
        flow.append(Paragraph("Transcript excerpt", styles["small"]))
        flow.append(Paragraph(outputs["transcript"][:900], styles["body"]))

    for key, heading in (
        ("summary", "Generated summary"),
        ("brief", "Fusion brief"),
    ):
        value = outputs.get(key)
        if isinstance(value, str) and value:
            flow.append(Paragraph(heading, styles["small"]))
            flow.append(Paragraph(value[:1400], styles["body"]))

    for key, heading in (
        ("captions", "Scene captions"),
        ("correlations", "Candidate links"),
        ("objects", "Estimated objects"),
    ):
        value = outputs.get(key)
        if isinstance(value, list) and value:
            flow.append(Paragraph(heading, styles["small"]))
            for item in value[:6]:
                text = json.dumps(item, default=str)[:260]
                flow.append(Paragraph(f"• {text}", styles["small"]))

    return flow


def build_report(
    *,
    case: dict,
    evidence: list[dict],
    results: list[dict],
    audit: list[dict],
    output_path: Path,
    vault: Path,
    generated_by: str,
) -> dict:
    styles = _styles()
    generated_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")

    document = SimpleDocTemplate(
        str(output_path),
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=22 * mm,
        title=f"Crime Vision AI dossier {case.get('case_number', '')}",
        author="Crime Vision AI",
        subject="Investigative decision support dossier",
    )

    story: list = [
        Paragraph("Forensic Analysis Dossier", styles["title"]),
        Paragraph(
            f"{case.get('case_number', '')} · {case.get('title', '')}", styles["subtitle"]
        ),
        Spacer(1, 6),
    ]

    story.append(
        _kv(
            [
                ("Case status", str(case.get("status", "")).replace("_", " ").title()),
                ("Lead officer", case.get("lead_officer_name") or "unassigned"),
                ("Generated", generated_at),
                ("Generated by", generated_by),
                ("Evidence items", str(len(evidence))),
                ("Analysis results", str(len(results))),
            ]
        )
    )

    story.append(Spacer(1, 6))
    disclaimer = Table(
        [[Paragraph(f"<b>Decision support only.</b> {DISCLAIMER}", styles["disclaimer"])]],
        colWidths=[174 * mm],
    )
    disclaimer.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fdf4e3")),
                ("BOX", (0, 0), (-1, -1), 0.6, AMBER),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(disclaimer)

    if case.get("summary"):
        story.append(Paragraph("Case summary", styles["h2"]))
        story.append(Paragraph(case["summary"], styles["body"]))

    story.append(Paragraph("Evidence integrity", styles["h2"]))
    rows = [["#", "File", "Type", "Size", "SHA-256"]]
    for index, item in enumerate(evidence, start=1):
        rows.append(
            [
                str(index),
                Paragraph(item.get("original_filename", ""), styles["small"]),
                item.get("modality", ""),
                f"{item.get('file_size', 0) / 1024:.0f} KB",
                Paragraph(item.get("sha256_hash", ""), styles["mono"]),
            ]
        )
    story.append(_table(rows, [8 * mm, 44 * mm, 16 * mm, 18 * mm, 88 * mm]))
    story.append(
        Paragraph(
            "Hashes are computed on ingest and re-verified on demand. Originals are "
            "stored read-only and never overwritten.",
            styles["small"],
        )
    )

    story.append(PageBreak())

    grouped: dict[int, list[dict]] = {}
    for result in results:
        grouped.setdefault(result.get("evidence_id", 0), []).append(result)

    for item in evidence:
        item_results = grouped.get(item.get("id", 0), [])
        if not item_results:
            continue
        story.append(
            Paragraph(
                f"{item.get('original_filename', '')} · {item.get('modality', '')}",
                styles["h2"],
            )
        )
        for result in item_results:
            story.extend(_result_block(result, vault, styles))
            story.append(Spacer(1, 6))

    if audit:
        story.append(Paragraph("Audit trail (most recent first)", styles["h2"]))
        rows = [["Timestamp", "Actor", "Action", "Entity"]]
        for entry in audit[:60]:
            rows.append(
                [
                    Paragraph(entry.get("timestamp", ""), styles["mono"]),
                    Paragraph(entry.get("user_name") or "system", styles["small"]),
                    Paragraph(entry.get("action", ""), styles["small"]),
                    Paragraph(
                        f"{entry.get('entity_type') or ''} {entry.get('entity_id') or ''}".strip(),
                        styles["small"],
                    ),
                ]
            )
        story.append(_table(rows, [40 * mm, 34 * mm, 56 * mm, 44 * mm]))

    story.append(Spacer(1, 8))
    story.append(
        Paragraph(
            "This dossier is hash-stamped, not digitally signed. Its integrity can be "
            "checked by re-hashing the evidence files listed above. No chain-of-custody "
            "claim is made beyond the audit trail reproduced here.",
            styles["small"],
        )
    )

    document.build(story, onFirstPage=_footer, onLaterPages=_footer)

    digest = hashlib.sha256(output_path.read_bytes()).hexdigest()
    return {
        "path": str(output_path),
        "sha256": digest,
        "generated_at": generated_at,
        "bytes": output_path.stat().st_size,
    }
