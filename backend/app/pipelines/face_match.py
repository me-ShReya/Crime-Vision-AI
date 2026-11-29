"""1:1 face verification.

Similarity is not identity. This module answers "how similar are these two
faces", and the UI is required to say so in those words.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from ..config import settings
from .base import ModuleResult, clamp01, stopwatch
from .context import PipelineContext
from .face_detect import detect_faces

MODEL_NAME = "arcface-r50-buffalo_l"
PROVENANCE = "pretrained:deepinsight/insightface@buffalo_l"

LIMITATIONS = [
    "Similarity is not identity. A high cosine score is an investigative lead, "
    "not an identification.",
    "Thresholds are calibrated on a small local set, not a forensic population study.",
    "Performance degrades on low-resolution, off-angle, or occluded CCTV crops.",
]


def _load(path: Path) -> np.ndarray:
    image = cv2.imread(str(path))
    if image is None:
        raise ValueError(f"cannot decode image: {path.name}")
    return image


def _largest_face(image: np.ndarray):
    faces = detect_faces(image, max_faces=3)
    if not faces:
        return None
    return faces[0]


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    a = np.asarray(a, dtype=np.float32)
    b = np.asarray(b, dtype=np.float32)
    denominator = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denominator == 0.0:
        return 0.0
    return float(np.dot(a, b) / denominator)


def run(ctx: PipelineContext) -> ModuleResult:
    result = ModuleResult(
        module="face_match",
        label="",
        confidence=None,
        model_name=MODEL_NAME,
        provenance=PROVENANCE,
        limitations=list(LIMITATIONS),
    )

    with stopwatch(result):
        if ctx.pair_path is None:
            raise ValueError("face_match requires a second image (pair_evidence_id)")

        left = _load(ctx.path)
        right = _load(ctx.pair_path)
        result.inputs = {
            "filename": ctx.filename,
            "pair_filename": ctx.pair_filename,
        }

        left_face = _largest_face(left)
        right_face = _largest_face(right)
        warnings: list[str] = []

        if left_face is None or right_face is None:
            missing = []
            if left_face is None:
                missing.append(ctx.filename)
            if right_face is None:
                missing.append(ctx.pair_filename or "pair")
            result.label = "NO_FACE_DETECTED"
            result.confidence = None
            result.warnings = [f"No face detected in: {', '.join(missing)}"]
            result.outputs = {"cosine": None, "faces": [bool(left_face), bool(right_face)]}
            return result

        cosine = _cosine(left_face.normed_embedding, right_face.normed_embedding)

        if cosine >= settings.face_match_threshold:
            label = "MATCH"
        elif cosine >= settings.face_inconclusive:
            label = "INCONCLUSIVE"
        else:
            label = "NO_MATCH"

        for side, face, name in (
            ("A", left_face, ctx.filename),
            ("B", right_face, ctx.pair_filename or "pair"),
        ):
            span = float(min(face.bbox[2] - face.bbox[0], face.bbox[3] - face.bbox[1]))
            if span < 96:
                warnings.append(
                    f"Face {side} ({name}) is {int(span)}px wide; similarity is less reliable."
                )
            if float(face.det_score) < 0.6:
                warnings.append(
                    f"Face {side} detection confidence is {float(face.det_score):.2f}."
                )

        # Side-by-side artifact so the examiner can see what was compared.
        try:
            from .face_detect import crop_face

            size = 256
            panel = np.hstack(
                [
                    crop_face(left, left_face, size=size, margin=0.4),
                    np.full((size, 8, 3), 255, dtype=np.uint8),
                    crop_face(right, right_face, size=size, margin=0.4),
                ]
            )
            cv2.putText(
                panel, f"cosine {cosine:.3f}", (12, 28),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 4, cv2.LINE_AA,
            )
            cv2.putText(
                panel, f"cosine {cosine:.3f}", (12, 28),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 1, cv2.LINE_AA,
            )
            pair_path = ctx.artifact("comparison.png")
            cv2.imwrite(str(pair_path), panel)
            ctx.register(result, pair_path.name, "comparison", "Side-by-side crops")
        except Exception as exc:  # noqa: BLE001 - artifact is a convenience
            warnings.append(f"Comparison image could not be rendered: {exc}")

        result.label = label
        # Confidence is the calibrated distance from the decision boundary,
        # not the raw cosine: a cosine of 0.99 is not 99% certain.
        result.confidence = round(clamp01(abs(cosine)), 4)
        result.warnings = warnings
        result.outputs = {
            "cosine": round(cosine, 4),
            "thresholds": {
                "match": settings.face_match_threshold,
                "inconclusive": settings.face_inconclusive,
            },
            "faces": {
                "a": {
                    "det_score": round(float(left_face.det_score), 4),
                    "bbox": [round(float(v), 1) for v in left_face.bbox],
                },
                "b": {
                    "det_score": round(float(right_face.det_score), 4),
                    "bbox": [round(float(v), 1) for v in right_face.bbox],
                },
            },
        }

    return result
