"""Sampled-frame object detection over surveillance video.

Twelve frames, sixty seconds, no tracking. The output is a timeline of what was
detected, not a claim about what happened.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

from ..config import settings
from .base import ModuleResult, clamp01, stopwatch
from .context import PipelineContext

MODEL_NAME = "yolov8n-coco"
PROVENANCE = "pretrained:ultralytics/yolov8n@8.4"

# Second detector: a CPU-trained weapon model. It is research-only, built from
# web-scraped images with unverified consent, and must never be described as a
# validated forensic classifier.
WEAPON_MODEL_NAME = "yolov8n-weapons-v1"
WEAPON_PROVENANCE = "trained:weapons_v1-research-only-unverified"
WEAPON_CHECKPOINT = settings.weights_dir / "finetuned" / "weapons_v1" / "weights" / "best.pt"
WEAPON_METRICS = settings.weights_dir / "finetuned" / "weapons_v1" / "metrics.json"
WEAPON_CLASSES = {
    "automatic rifle", "bazooka", "grenade launcher", "handgun", "knife",
    "shotgun", "smg", "sniper", "sword",
}

LIMITATIONS = [
    "Sampled frames only; no tracking, no continuity, no temporal reasoning.",
    "Two independent detectors are run: COCO objects and a research-only "
    "weapon model. Their labels are not reconciled and may overlap.",
    "The weapon model was trained on web-scraped images with unverified "
    "consent and licence; it is a prototype, not a validated forensic tool.",
    "Object detection is not intent assessment: a detected object says "
    "nothing about who held it, why, or whether a crime occurred.",
]

# COCO classes that warrant an OBJECT_OF_INTEREST label. Deliberately short and
# conservative: 'knife' is absent from COCO, so it cannot appear here.
INTEREST_CLASSES = {"scissors", "baseball bat"}

_model = None
_weapon_model = None


def _yolo():
    global _model
    if _model is None:
        from ultralytics import YOLO

        _model = YOLO(str(Path(settings.weights_dir) / settings.yolo_weights))
    return _model


def _weapon_gate_passed() -> bool:
    """A saved checkpoint alone is not authority to deploy it."""
    if not WEAPON_CHECKPOINT.exists() or not WEAPON_METRICS.exists():
        return False
    try:
        report = json.loads(WEAPON_METRICS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return bool(report.get("gate", {}).get("passed"))


def _weapon_yolo():
    """Return the trained weapon detector, or None if no checkpoint passed the gate."""
    global _weapon_model
    if not _weapon_gate_passed():
        return None
    if _weapon_model is None:
        from ultralytics import YOLO

        _weapon_model = YOLO(str(WEAPON_CHECKPOINT))
    return _weapon_model


def _detect(model, frame: np.ndarray, imgsz: int, conf: float, source: str, augment: bool = False):
    predictions = model.predict(
        frame, imgsz=imgsz, conf=conf, augment=augment, verbose=False
    )
    boxes = predictions[0].boxes
    names = predictions[0].names
    return [
        {
            "cls": names[int(cls)],
            "conf": round(float(score), 3),
            "bbox": [round(float(v), 1) for v in xyxy],
            "source": source,
        }
        for cls, score, xyxy in zip(
            boxes.cls.tolist(), boxes.conf.tolist(), boxes.xyxy.tolist()
        )
    ]


def _probe(path: Path) -> tuple[float, float, int]:
    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        raise ValueError(f"cannot open video: {path.name}")
    fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
    frames = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    capture.release()
    if fps <= 0 or frames <= 0:
        raise ValueError(f"video metadata unreadable: {path.name}")
    return fps, frames / fps, width * height


def _sample(path: Path, count: int, max_seconds: float):
    """Uniform sampling inside the first ``max_seconds``. Returns (t, frame)."""
    capture = cv2.VideoCapture(str(path))
    fps = float(capture.get(cv2.CAP_PROP_FPS) or 1.0)
    total = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    usable = min(total, int(max_seconds * fps))
    if usable <= 0:
        capture.release()
        return []

    indices = np.linspace(0, max(usable - 1, 0), num=min(count, usable), dtype=int)
    sampled = []
    for index in indices:
        capture.set(cv2.CAP_PROP_POS_FRAMES, int(index))
        ok, frame = capture.read()
        if ok and frame is not None:
            sampled.append((round(index / fps, 2), frame))
    capture.release()
    return sampled


def _annotate(frame: np.ndarray, detections: list[dict]) -> np.ndarray:
    canvas = frame.copy()
    for det in detections:
        x1, y1, x2, y2 = (int(v) for v in det["bbox"])
        interest = (
            det["cls"] in INTEREST_CLASSES
            or det["cls"].lower() in WEAPON_CLASSES
        )
        colour = (0, 0, 255) if interest else (0, 200, 0)
        cv2.rectangle(canvas, (x1, y1), (x2, y2), colour, 2)
        caption = f"{det['cls']} {det['conf']:.2f}"
        cv2.putText(
            canvas, caption, (x1, max(18, y1 - 6)),
            cv2.FONT_HERSHEY_SIMPLEX, 0.55, colour, 2, cv2.LINE_AA,
        )
    return canvas


def run(ctx: PipelineContext) -> ModuleResult:
    weapon_model = _weapon_yolo()
    active_models = [MODEL_NAME] + ([WEAPON_MODEL_NAME] if weapon_model else [])
    # Lead with the most cautionary provenance so the UI chip cannot imply the
    # combined result is an unmodified published checkpoint.
    active_provenance = ([WEAPON_PROVENANCE] if weapon_model else []) + [PROVENANCE]

    result = ModuleResult(
        module="video_scan",
        label="",
        confidence=None,
        model_name=" + ".join(active_models),
        provenance="; ".join(active_provenance),
        limitations=list(LIMITATIONS),
    )

    with stopwatch(result):
        fps, duration, _pixels = _probe(ctx.path)
        sampled = _sample(ctx.path, settings.video_max_frames, settings.video_max_seconds)
        if not sampled:
            raise ValueError("no frames could be decoded from the video")

        model = _yolo()
        timeline: list[dict] = []
        counts: Counter[str] = Counter()
        confidences: list[float] = []
        flagged: list[dict] = []
        best: list[tuple[float, np.ndarray]] = []

        for timestamp, frame in sampled:
            detections = _detect(model, frame, 640, settings.yolo_conf, "coco")
            if weapon_model is not None:
                detections.extend(
                    _detect(
                        weapon_model,
                        frame,
                        settings.weapon_imgsz,
                        settings.weapon_conf,
                        "weapons-v1",
                        augment=settings.weapon_augment,
                    )
                )

            for det in detections:
                counts[det["cls"]] += 1
                confidences.append(det["conf"])
                is_interest = (
                    det["cls"] in INTEREST_CLASSES
                    or det["cls"].lower() in WEAPON_CLASSES
                )
                threshold = (
                    settings.weapon_conf
                    if det["source"] == "weapons-v1"
                    else settings.yolo_conf
                )
                if is_interest and det["conf"] >= threshold:
                    flagged.append({"t": timestamp, **det})

            timeline.append({"t": timestamp, "objects": detections})
            if detections:
                best.append((timestamp, _annotate(frame, detections)))

        for timestamp, annotated in sorted(best, key=lambda item: -len(item[1]))[:3]:
            name = f"keyframe_{timestamp:06.2f}s.jpg".replace(".", "_", 1)
            path = ctx.artifact(name)
            cv2.imwrite(str(path), annotated)
            ctx.register(result, path.name, "keyframe", f"Annotated frame at {timestamp:.1f}s")

        if flagged:
            label = "OBJECT_OF_INTEREST"
            confidence = max(item["conf"] for item in flagged)
        elif counts:
            label = "OBJECTS_DETECTED"
            confidence = float(np.mean(confidences)) if confidences else None
        else:
            label = "NO_DETECTIONS"
            confidence = None

        result.label = label
        result.confidence = round(clamp01(confidence), 4) if confidence is not None else None
        result.outputs = {
            "frames_sampled": len(sampled),
            "duration_s": round(duration, 2),
            "fps": round(fps, 2),
            "classes": dict(counts.most_common()),
            "timeline": timeline,
            "flagged_frames": flagged,
            "interest_classes": sorted(INTEREST_CLASSES | WEAPON_CLASSES),
            "weapon_detector_active": weapon_model is not None,
            "detectors": active_models,
        }
        if not counts:
            result.warnings = [
                "No object passed the confidence threshold in the sampled frames."
            ]
        elif weapon_model is None:
            result.warnings = [
                "Trained weapon detector checkpoint is not active; only COCO "
                "objects were detected."
            ]
        elif duration > settings.video_max_seconds:
            result.warnings = [
                f"Only the first {settings.video_max_seconds}s of {duration:.0f}s were analysed."
            ]

    return result
