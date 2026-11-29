"""Sampled-frame object detection over surveillance video.

Twelve frames, sixty seconds, no tracking. The output is a timeline of what was
detected, not a claim about what happened.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import cv2
import numpy as np

from ..config import settings
from .base import ModuleResult, clamp01, stopwatch
from .context import PipelineContext

MODEL_NAME = "yolov8n-coco"
PROVENANCE = "pretrained:ultralytics/yolov8n@8.4"

LIMITATIONS = [
    "Sampled frames only; no tracking, no continuity, no temporal reasoning.",
    "COCO classes do not include firearms, so a weapon may be missed entirely.",
    "Not a weapon classifier: a detected 'scissors' or 'baseball bat' is an "
    "object class, not an assessment of intent.",
]

# COCO classes that warrant an OBJECT_OF_INTEREST label. Deliberately short and
# conservative: 'knife' is absent from COCO, so it cannot appear here.
INTEREST_CLASSES = {"scissors", "baseball bat"}

_model = None


def _yolo():
    global _model
    if _model is None:
        from ultralytics import YOLO

        _model = YOLO(str(Path(settings.weights_dir) / settings.yolo_weights))
    return _model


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
        colour = (0, 0, 255) if det["cls"] in INTEREST_CLASSES else (0, 200, 0)
        cv2.rectangle(canvas, (x1, y1), (x2, y2), colour, 2)
        caption = f"{det['cls']} {det['conf']:.2f}"
        cv2.putText(
            canvas, caption, (x1, max(18, y1 - 6)),
            cv2.FONT_HERSHEY_SIMPLEX, 0.55, colour, 2, cv2.LINE_AA,
        )
    return canvas


def run(ctx: PipelineContext) -> ModuleResult:
    result = ModuleResult(
        module="video_scan",
        label="",
        confidence=None,
        model_name=MODEL_NAME,
        provenance=PROVENANCE,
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
            predictions = model.predict(
                frame, imgsz=640, conf=settings.yolo_conf, verbose=False
            )
            boxes = predictions[0].boxes
            names = predictions[0].names
            detections = [
                {
                    "cls": names[int(cls)],
                    "conf": round(float(conf), 3),
                    "bbox": [round(float(v), 1) for v in xyxy],
                }
                for cls, conf, xyxy in zip(
                    boxes.cls.tolist(), boxes.conf.tolist(), boxes.xyxy.tolist()
                )
            ]

            for det in detections:
                counts[det["cls"]] += 1
                confidences.append(det["conf"])
                if det["cls"] in INTEREST_CLASSES and det["conf"] >= settings.yolo_conf:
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
            "interest_classes": sorted(INTEREST_CLASSES),
        }
        if not counts:
            result.warnings = [
                "No COCO object passed the confidence threshold in the sampled frames."
            ]
        elif duration > settings.video_max_seconds:
            result.warnings = [
                f"Only the first {settings.video_max_seconds}s of {duration:.0f}s were analysed."
            ]

    return result
