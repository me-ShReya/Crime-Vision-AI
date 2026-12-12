"""Video action and motion cues from sampled surveillance frames.

This module does not claim to recognise crimes. It reports coarse motion cues
and the co-occurrence of people with objects of interest across sampled frames.
Outputs are investigative leads for a qualified examiner.
"""

from __future__ import annotations

import json
from collections import Counter

import cv2
import numpy as np

from ..config import settings
from .base import ModuleResult, clamp01, stopwatch
from .context import PipelineContext
from .video_scan import _detect, _sample, _weapon_gate_passed, _weapon_yolo, _yolo

MODEL_NAME = "optical-flow-motion-cues + yolov8n-coco"
PROVENANCE = "heuristic:motion-cues-v1; pretrained:ultralytics/yolov8n@8.4"

LIMITATIONS = [
    "Action cues are heuristic motion estimates from sampled frames, not a trained action-recognition model.",
    "Motion can be caused by camera shake, compression, lighting, or background movement.",
    "Object/action co-occurrence is not proof of intent, identity, or a crime.",
    "Video is sampled; actions between sampled frames may be missed.",
    "Decision support only; a qualified examiner must review the original video.",
]

WEAPON_CLASSES = {
    "automatic rifle", "bazooka", "grenade launcher", "handgun", "knife",
    "shotgun", "smg", "sniper", "sword", "scissors", "baseball bat",
}


def _motion_label(score: float) -> str:
    if score >= 18.0:
        return "HIGH_MOTION"
    if score >= 7.0:
        return "MODERATE_MOTION"
    if score >= 2.0:
        return "LOW_MOTION"
    return "MINIMAL_MOTION"


def _event_cues(persons: int, weapons: int, motion: str, moving_objects: int) -> list[str]:
    cues: list[str] = []
    if persons > 0 and motion in {"HIGH_MOTION", "MODERATE_MOTION"}:
        cues.append("person_in_motion")
    if persons >= 2 and motion in {"HIGH_MOTION", "MODERATE_MOTION"}:
        cues.append("multiple_people_moving")
    if weapons > 0 and persons > 0:
        cues.append("person_and_object_of_interest_same_frame")
    if moving_objects > 0 and persons == 0:
        cues.append("object_motion_without_visible_person")
    if not cues:
        cues.append("no_notable_action_cue")
    return cues


def run(ctx: PipelineContext) -> ModuleResult:
    weapon_model = _weapon_yolo()
    result = ModuleResult(
        module="action_scan",
        label="",
        confidence=None,
        model_name=MODEL_NAME + (" + yolov8n-weapons-v1" if weapon_model else ""),
        provenance=PROVENANCE + ("; trained:weapons_v1-research-only-unverified" if weapon_model else ""),
        limitations=list(LIMITATIONS),
    )

    with stopwatch(result):
        sampled = _sample(ctx.path, settings.video_max_frames, settings.video_max_seconds)
        if len(sampled) < 2:
            raise ValueError("video needs at least two decodable frames for motion cues")

        model = _yolo()
        prev_gray = None
        events: list[dict] = []
        cue_counts: Counter[str] = Counter()
        max_motion = 0.0

        for timestamp, frame in sampled:
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            motion_score = 0.0
            moving_regions: list[dict] = []
            if prev_gray is not None:
                flow = cv2.calcOpticalFlowFarneback(
                    prev_gray, gray, None, 0.5, 2, 15, 2, 5, 1.2, 0
                )
                mag, _ang = cv2.cartToPolar(flow[..., 0], flow[..., 1])
                motion_score = float(np.median(mag) * 10.0)
                threshold = max(2.5, float(np.percentile(mag, 92)))
                mask = (mag >= threshold).astype(np.uint8)
                mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
                contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                h, w = gray.shape[:2]
                for contour in contours[:8]:
                    x, y, cw, ch = cv2.boundingRect(contour)
                    if cw * ch < (h * w * 0.01):
                        continue
                    moving_regions.append({"bbox": [int(x), int(y), int(x + cw), int(y + ch)]})
            prev_gray = gray
            max_motion = max(max_motion, motion_score)

            detections = _detect(model, frame, 640, settings.yolo_conf, "coco")
            if weapon_model is not None:
                detections.extend(_detect(weapon_model, frame, settings.weapon_imgsz, settings.weapon_conf, "weapons-v1", augment=settings.weapon_augment))

            persons = sum(1 for d in detections if d["cls"] == "person")
            weapons = sum(1 for d in detections if d["cls"].lower() in WEAPON_CLASSES)
            motion = _motion_label(motion_score)
            cues = _event_cues(persons, weapons, motion, len(moving_regions))
            for cue in cues:
                cue_counts[cue] += 1

            events.append(
                {
                    "t": timestamp,
                    "motion_score": round(motion_score, 3),
                    "motion_level": motion,
                    "persons": persons,
                    "objects_of_interest": weapons,
                    "moving_regions": len(moving_regions),
                    "cues": cues,
                    "detections": [
                        {"cls": d["cls"], "conf": d["conf"], "source": d["source"]}
                        for d in detections[:20]
                    ],
                }
            )

        notable = [e for e in events if e["cues"] != ["no_notable_action_cue"]]
        if notable:
            label = "ACTION_CUES_DETECTED"
            confidence = clamp01(min(1.0, (max_motion / 25.0) * 0.6 + (len(notable) / max(1, len(events))) * 0.4))
        else:
            label = "NO_NOTABLE_ACTION_CUES"
            confidence = clamp01(1.0 - min(1.0, max_motion / 25.0))

        summary = (
            f"{len(notable)} of {len(events)} sampled frames show motion/object cues; "
            f"peak motion score {max_motion:.2f}. "
            "Cues are heuristic and require examiner review."
        )
        payload = {
            "disclaimer": "Decision support only. Action cues are heuristic, not crime classification or intent assessment.",
            "frames_sampled": len(events),
            "events": events,
            "cue_counts": dict(cue_counts),
            "peak_motion_score": round(max_motion, 3),
            "summary": summary,
        }
        json_path = ctx.artifact("action_cues.json")
        json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        ctx.register(result, json_path.name, "json", "Action/motion cues per sampled frame")

        result.label = label
        result.confidence = round(confidence, 4)
        result.inputs = {"filename": ctx.filename, "frames_sampled": len(events)}
        result.outputs = payload
        if max_motion < 2.0:
            result.warnings = ["Very little frame-to-frame motion was measured; camera may be static or frames too sparse."]

    return result
