"""Local BLIP scene description for images and sampled video frames.

The captioner describes visible scene content only. It does not identify
people, infer intent, or establish that an event is criminal. Every caption is
a lead for a human examiner, not a finding.
"""

from __future__ import annotations

import json

import cv2
from PIL import Image

from ..config import settings
from .base import ModuleResult, stopwatch
from .context import PipelineContext
from .local_models import caption_image
from .video_scan import _sample

MODEL_NAME = "blip-image-captioning-base"
PROVENANCE = "pretrained:Salesforce/blip-image-captioning-base@bsd-3-clause"

LIMITATIONS = [
    "BLIP captions are English-only and can omit or hallucinate detail.",
    "Captions describe visible content; they do not identify people or infer intent.",
    "Video is sampled, not tracked: continuity between frames is not established.",
    "Outputs are decision support and require human verification.",
]

PROMPT = "A surveillance frame showing"


def _pil(frame):
    return Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))


def run(ctx: PipelineContext) -> ModuleResult:
    result = ModuleResult(
        module="scene_describe",
        label="",
        confidence=None,
        model_name=MODEL_NAME,
        provenance=PROVENANCE,
        limitations=list(LIMITATIONS),
    )

    with stopwatch(result):
        captions: list[dict] = []
        if ctx.modality == "IMAGE":
            frame = cv2.imread(str(ctx.path))
            if frame is None:
                raise ValueError(f"cannot read image: {ctx.filename}")
            captions.append(
                {
                    "t": 0.0,
                    "caption": caption_image(_pil(frame), PROMPT),
                }
            )
        else:
            sampled = _sample(
                ctx.path,
                min(settings.video_max_frames, 8),
                settings.video_max_seconds,
            )
            if not sampled:
                raise ValueError("no frames could be decoded from the video")
            for timestamp, frame in sampled:
                captions.append(
                    {
                        "t": timestamp,
                        "caption": caption_image(_pil(frame), PROMPT),
                    }
                )

        # A compact, non-interpretive summary: unique captions in time order.
        seen: set[str] = set()
        unique: list[str] = []
        for item in captions:
            text = item["caption"].strip()
            if text and text.lower() not in seen:
                seen.add(text.lower())
                unique.append(text)
        summary = "; ".join(unique[:6]) or "No scene description was produced."

        payload = {
            "disclaimer": "Decision support only. Captions are model output, not findings.",
            "source": ctx.filename,
            "captions": captions,
            "summary": summary,
        }
        json_path = ctx.artifact("scene_description.json")
        json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        ctx.register(result, json_path.name, "json", "Scene descriptions with timestamps")

        md_lines = [
            "# Scene description",
            "",
            "Decision support only. Captions are model output, not findings.",
            "",
            f"Source: {ctx.filename}",
            "",
        ]
        for item in captions:
            md_lines.append(f"- **{item['t']:.2f}s** — {item['caption']}")
        md_lines.extend(["", "## Summary", "", summary, ""])
        md_path = ctx.artifact("scene_description.md")
        md_path.write_text("\n".join(md_lines), encoding="utf-8")
        ctx.register(result, md_path.name, "document", "Readable scene description")

        result.label = "SCENE_DESCRIBED"
        result.inputs = {"filename": ctx.filename, "modality": ctx.modality}
        result.outputs = payload

    return result
