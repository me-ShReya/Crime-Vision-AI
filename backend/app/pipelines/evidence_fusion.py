"""Multimodal evidence fusion across completed case results.

Fusion combines structured observations from different modules/evidence items.
It uses the local Qwen model only to phrase a grounded brief; all links are
derived deterministically from the indexed outputs. It never merges identities
or claims that correlated events are causally related.
"""

from __future__ import annotations

import json
from collections import defaultdict
from typing import Any

from .base import ModuleResult, stopwatch
from .context import PipelineContext
from .local_models import chat_complete

MODEL_NAME = "deterministic-fusion + qwen2.5-0.5b-instruct"
PROVENANCE = "deterministic:case-result-index-v1; pretrained:Qwen/Qwen2.5-0.5B-Instruct@apache-2.0"

LIMITATIONS = [
    "Fusion links are leads based on time and modality, not causal findings.",
    "The local LLM brief is grounded in indexed module outputs and may omit detail.",
    "No identity is merged across evidence; identity remains 1:1 and opt-in only.",
    "Decision support only; human review is required before any use.",
]

COMPLEMENTARY = {
    ("AUDIO", "VIDEO"),
    ("IMAGE", "AUDIO"),
    ("DOC", "VIDEO"),
    ("DOC", "AUDIO"),
    ("DNA", "VIDEO"),
}


def _modality_of(filename: str) -> str:
    suffix = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if suffix in {"jpg", "jpeg", "png", "webp"}:
        return "IMAGE"
    if suffix in {"mp4", "mov"}:
        return "VIDEO"
    if suffix in {"wav", "mp3", "m4a", "ogg"}:
        return "AUDIO"
    if suffix in {"csv"}:
        return "DNA"
    return "DOC"


def run(ctx: PipelineContext) -> ModuleResult:
    result = ModuleResult(
        module="evidence_fusion",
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
        by_modality: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for item in events:
            modality = _modality_of(str(item.get("filename") or ""))
            item["modality"] = modality
            by_modality[modality].append(item)

        links: list[dict[str, Any]] = []
        for index, first in enumerate(events):
            for second in events[index + 1 :]:
                first_offset = first.get("offset_s")
                second_offset = second.get("offset_s")
                reasons: list[str] = []
                delta: float | None = None
                if (
                    isinstance(first_offset, (int, float))
                    and isinstance(second_offset, (int, float))
                    and abs(float(first_offset) - float(second_offset)) <= 5.0
                ):
                    delta = round(abs(float(first_offset) - float(second_offset)), 2)
                    reasons.append("time_proximity")
                pair = tuple(sorted((first["modality"], second["modality"])))
                if pair in COMPLEMENTARY:
                    reasons.append("complementary_modalities")
                if not reasons:
                    continue
                links.append(
                    {
                        "from": {
                            "evidence_id": first.get("evidence_id"),
                            "module": first.get("module"),
                            "modality": first["modality"],
                        },
                        "to": {
                            "evidence_id": second.get("evidence_id"),
                            "module": second.get("module"),
                            "modality": second["modality"],
                        },
                        "reasons": reasons,
                        "delta_s": delta,
                        "confidence": None,
                    }
                )
        links = links[:200]

        digest_lines = []
        for modality, items in sorted(by_modality.items()):
            digest_lines.append(f"{modality}: {len(items)} result(s)")
            for item in items[:8]:
                digest_lines.append(
                    f"  evidence {item.get('evidence_id')} {item.get('module')}: "
                    f"{str(item.get('summary') or '')[:240]}"
                )
        digest = "\n".join(digest_lines) or "No completed results in this case."

        brief = chat_complete(
            question=(
                "Write a short neutral fusion brief. Group observations by "
                "modality, name open questions, and state what cannot be "
                "concluded. Do not identify people or imply guilt."
            ),
            context=digest,
        )

        payload = {
            "disclaimer": "Decision support only. Fusion links are leads, not findings.",
            "case_id": ctx.case_id,
            "modality_matrix": {key: len(value) for key, value in sorted(by_modality.items())},
            "links": links,
            "brief": brief,
            "open_questions": [
                "Are the time references recorded from the same clock source?",
                "Do the linked observations survive review of the original evidence?",
                "What alternative explanations remain untested?",
            ],
        }
        json_path = ctx.artifact("fusion.json")
        json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        ctx.register(result, json_path.name, "json", "Multimodal fusion brief")

        md_path = ctx.artifact("fusion.md")
        md_lines = [
            "# Multimodal fusion brief",
            "",
            "Decision support only. Fusion links are leads, not findings.",
            "",
            "## Modality coverage",
            "",
        ]
        for key, count in payload["modality_matrix"].items():
            md_lines.append(f"- {key}: {count} result(s)")
        md_lines.extend(["", "## Neutral brief", "", brief, "", "## Candidate links", ""])
        for link in links:
            md_lines.append(
                f"- evidence {link['from']['evidence_id']} ({link['from']['modality']}/"
                f"{link['from']['module']}) ↔ evidence {link['to']['evidence_id']} "
                f"({link['to']['modality']}/{link['to']['module']}): "
                f"{', '.join(link['reasons'])}"
            )
        if not links:
            md_lines.append("- No candidate links from the available results.")
        md_lines.extend(["", "## Open questions", ""])
        md_lines.extend(f"- {question}" for question in payload["open_questions"])
        md_lines.append("")
        md_path.write_text("\n".join(md_lines), encoding="utf-8")
        ctx.register(result, md_path.name, "document", "Readable fusion brief")

        result.label = "FUSION_BRIEF_GENERATED"
        result.inputs = {"case_id": ctx.case_id, "results": len(events)}
        result.outputs = payload

    return result
