"""Case-wide forensic timeline from stored module results.

The worker injects a read-only digest of every completed result in the case.
This module orders those observations and links events that are close in
recorded time. Links are investigative leads for an examiner, not a narrative
of what happened.
"""

from __future__ import annotations

import json
from typing import Any

from .base import ModuleResult, stopwatch
from .context import PipelineContext

MODEL_NAME = "deterministic-case-timeline"
PROVENANCE = "deterministic:case-result-index-v1"

LIMITATIONS = [
    "The timeline is built from previously completed module outputs only.",
    "Timestamps may be recording time or analysis time; the source is shown per event.",
    "Temporal proximity is a lead, not proof of a relationship.",
    "Decision support only; no conclusion about events or responsibility is made.",
]

WINDOW_SECONDS = 5.0


def _event_time(event: dict[str, Any]) -> str:
    captured = event.get("captured_at")
    if captured:
        return str(captured)
    created = event.get("created_at")
    if created:
        return str(created)
    offset = event.get("offset_s")
    return f"T+{float(offset):.2f}s" if isinstance(offset, (int, float)) else "unknown"


def run(ctx: PipelineContext) -> ModuleResult:
    result = ModuleResult(
        module="forensic_timeline",
        label="",
        confidence=None,
        model_name=MODEL_NAME,
        provenance=PROVENANCE,
        limitations=list(LIMITATIONS),
    )

    with stopwatch(result):
        events: list[dict[str, Any]] = [
            dict(item) for item in (ctx.params.get("case_events") or []) if isinstance(item, dict)
        ]
        for item in events:
            item["timestamp"] = _event_time(item)
            item["summary"] = str(item.get("summary") or "")[:600]
        events.sort(
            key=lambda item: (
                item["timestamp"],
                float(item["offset_s"]) if isinstance(item.get("offset_s"), (int, float)) else 0.0,
            )
        )

        correlations: list[dict[str, Any]] = []
        for index, first in enumerate(events):
            first_offset = first.get("offset_s")
            if not isinstance(first_offset, (int, float)):
                continue
            for second in events[index + 1 :]:
                second_offset = second.get("offset_s")
                if not isinstance(second_offset, (int, float)):
                    continue
                delta = abs(float(second_offset) - float(first_offset))
                if delta > WINDOW_SECONDS:
                    continue
                if first["evidence_id"] == second["evidence_id"] and first["module"] == second["module"]:
                    continue
                correlations.append(
                    {
                        "from": {
                            "evidence_id": first["evidence_id"],
                            "module": first["module"],
                            "offset_s": first_offset,
                        },
                        "to": {
                            "evidence_id": second["evidence_id"],
                            "module": second["module"],
                            "offset_s": second_offset,
                        },
                        "delta_s": round(delta, 2),
                        "reason": "time_proximity",
                        "confidence": None,
                    }
                )
        correlations = correlations[:200]

        payload = {
            "disclaimer": "Decision support only. Temporal proximity is not proof of a link.",
            "case_id": ctx.case_id,
            "events": events,
            "correlations": correlations,
            "window_s": WINDOW_SECONDS,
        }
        json_path = ctx.artifact("timeline.json")
        json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        ctx.register(result, json_path.name, "json", "Case-wide forensic timeline")

        md_lines = [
            "# Forensic timeline",
            "",
            "Decision support only. Temporal proximity is not proof of a link.",
            "",
        ]
        for item in events:
            md_lines.append(
                f"- **{item['timestamp']}** — evidence {item['evidence_id']} "
                f"({item['filename']}), {item['module']}: {item['summary'][:220]}"
            )
        md_lines.extend(["", "## Candidate links", ""])
        for link in correlations:
            md_lines.append(
                f"- {link['from']['module']} @ {link['from']['offset_s']}s ↔ "
                f"{link['to']['module']} @ {link['to']['offset_s']}s "
                f"(Δ {link['delta_s']}s, time proximity)"
            )
        if not correlations:
            md_lines.append("- No candidate links inside the time window.")
        md_lines.append("")
        md_path = ctx.artifact("timeline.md")
        md_path.write_text("\n".join(md_lines), encoding="utf-8")
        ctx.register(result, md_path.name, "document", "Readable forensic timeline")

        result.label = "TIMELINE_GENERATED"
        result.inputs = {"case_id": ctx.case_id, "events": len(events)}
        result.outputs = {
            "disclaimer": payload["disclaimer"],
            "events": events,
            "correlations": correlations,
            "events_count": len(events),
            "correlations_count": len(correlations),
            "window_s": WINDOW_SECONDS,
        }

    return result
