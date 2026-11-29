"""Image verification: synthetic-face screening, ELA, and EXIF inspection.

Three independent signals, one verdict. The classifier is the only learned
component; ELA and EXIF are deterministic and are reported as context rather
than as evidence of manipulation on their own.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from ..config import settings
from .base import ModuleResult, clamp01, round_scores, stopwatch
from .context import PipelineContext

MODEL_NAME = "synthetic-image-classifier"
PROVENANCE = f"pretrained:{settings.deepfake_model}"

LIMITATIONS = [
    "Classifier detects AI-generated imagery. It does not detect splicing, "
    "cloning, or face-swap manipulation, which leave different artefacts.",
    "Trained mostly on portraits; scores on other subjects are unreliable.",
    "ELA is indicative only and is defeated by recompression.",
    "A high synthetic score is an investigative lead, not proof of fabrication.",
]

# Checkpoints in the wild use different label vocabularies for the same two
# classes. Normalise on meaning rather than on index, and fail loudly if the
# checkpoint is ambiguous rather than silently inverting the score.
REAL_HINTS = ("real", "hum", "human", "authentic", "genuine", "bona")
SYNTHETIC_HINTS = ("fake", "artificial", "ai", "synthetic", "generated", "deepfake", "gan")

_processor: Any | None = None
_model: Any | None = None
_labels: dict[int, str] = {}
_synthetic_index: int | None = None


def _resolve_synthetic_index(labels: dict[int, str]) -> int:
    for index, name in labels.items():
        lowered = name.strip().lower()
        if any(hint in lowered for hint in REAL_HINTS):
            continue
        if any(hint in lowered for hint in SYNTHETIC_HINTS):
            return index
    for index, name in labels.items():
        if any(hint in name.strip().lower() for hint in REAL_HINTS):
            # Only a "real" class is named; the other class is its complement.
            return next(i for i in labels if i != index)
    raise RuntimeError(f"cannot identify the synthetic class in checkpoint: {labels}")


def _classifier():
    global _processor, _model, _labels, _synthetic_index
    if _model is None:
        from transformers import AutoImageProcessor, AutoModelForImageClassification

        cache = str(Path(settings.weights_dir) / "hf")
        _processor = AutoImageProcessor.from_pretrained(
            settings.deepfake_model, cache_dir=cache
        )
        _model = AutoModelForImageClassification.from_pretrained(
            settings.deepfake_model, cache_dir=cache
        )
        _model.eval()
        _labels = {int(k): v for k, v in _model.config.id2label.items()}
        _synthetic_index = _resolve_synthetic_index(_labels)
    return _processor, _model, _labels, _synthetic_index


def _classify(crop_bgr: np.ndarray) -> dict[str, Any]:
    import cv2
    import torch

    processor, model, labels, synthetic_index = _classifier()
    rgb = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2RGB)
    inputs = processor(images=rgb, return_tensors="pt")
    with torch.no_grad():
        logits = model(**inputs).logits[0]
    probs = torch.softmax(logits, dim=-1).tolist()
    return {
        "synthetic": float(probs[synthetic_index]),
        "raw": {labels[i].lower(): float(p) for i, p in enumerate(probs)},
    }


def _ela(image_bgr: np.ndarray, quality: int = 90, amplify: int = 15):
    """Error level analysis. Returns (colour overlay, mean, p95)."""
    import cv2

    ok, buffer = cv2.imencode(".jpg", image_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        raise RuntimeError("ELA re-encode failed")
    resaved = cv2.imdecode(buffer, cv2.IMREAD_COLOR)

    difference = cv2.absdiff(image_bgr, resaved).astype(np.int16) * amplify
    difference = np.clip(difference, 0, 255).astype(np.uint8)
    gray = cv2.cvtColor(difference, cv2.COLOR_BGR2GRAY)
    overlay = cv2.applyColorMap(gray, cv2.COLORMAP_JET)
    return overlay, float(gray.mean()), float(np.percentile(gray, 95))


def _exif(path: Path) -> dict[str, Any]:
    from PIL import Image

    try:
        with Image.open(path) as handle:
            raw = handle.getexif()
            if not raw:
                return {}
            data: dict[str, Any] = {
                "make": raw.get(271),
                "model": raw.get(272),
                "software": raw.get(305),
                "datetime_original": raw.get(36867),
            }
            gps = raw.get_ifd(0x8825)
            if gps:
                data["gps"] = {str(k): str(v) for k, v in gps.items()}
            return {k: v for k, v in data.items() if v not in (None, "")}
    except Exception:  # noqa: BLE001 - EXIF is best effort, never fatal
        return {}


def run(ctx: PipelineContext) -> ModuleResult:
    import cv2

    result = ModuleResult(
        module="image_verify",
        label="",
        confidence=None,
        model_name=MODEL_NAME,
        provenance=PROVENANCE,
        limitations=list(LIMITATIONS),
    )

    with stopwatch(result):
        image = cv2.imread(str(ctx.path))
        if image is None:
            raise ValueError(f"cannot decode image: {ctx.filename}")

        height, width = image.shape[:2]
        result.inputs = {"filename": ctx.filename, "width": width, "height": height}

        exif = _exif(ctx.path)
        warnings: list[str] = []
        if exif:
            make = str(exif.get("make") or "")
            software = str(exif.get("software") or "")
            if software and make and make.split()[0].lower() not in software.lower():
                warnings.append("EXIF software differs from camera make.")
        else:
            warnings.append("No EXIF metadata present; provenance cannot be assessed.")

        overlay, ela_mean, ela_p95 = _ela(image)
        ela_path = ctx.artifact("ela_overlay.png")
        cv2.imwrite(str(ela_path), overlay)
        ctx.register(result, ela_path.name, "ela", "ELA overlay")

        from .face_detect import crop_face, detect_faces

        faces = detect_faces(image, max_faces=3)
        face_scores: list[dict[str, Any]] = []

        for index, face in enumerate(faces):
            crop = crop_face(image, face, size=224)
            crop_path = ctx.artifact(f"face_{index}.jpg")
            cv2.imwrite(str(crop_path), crop)
            ctx.register(result, crop_path.name, "crop", f"Face crop {index + 1}")

            scores = _classify(crop)
            fake = float(scores["synthetic"])
            box = [round(float(v), 1) for v in face.bbox]
            side = float(min(face.bbox[2] - face.bbox[0], face.bbox[3] - face.bbox[1]))
            face_scores.append(
                {
                    "index": index,
                    "bbox": box,
                    "det_score": round(float(face.det_score), 4),
                    "fake": round(fake, 4),
                    "scores": round_scores(scores["raw"]),
                }
            )
            if side < 96:
                warnings.append(
                    f"Face {index + 1} crop is {int(side)}px wide; confidence reduced."
                )

        max_fake = max((f["fake"] for f in face_scores), default=None)

        if not faces:
            label = "NO_FACE_DETECTED"
            confidence = None
            warnings.append("No face detected; classifier skipped, ELA and EXIF only.")
        elif max_fake is not None and max_fake >= settings.deepfake_threshold:
            label = "SYNTHETIC_SUSPECTED"
            confidence = clamp01(max_fake)
        elif max_fake is not None and max_fake >= settings.deepfake_inconclusive:
            label = "INCONCLUSIVE"
            confidence = clamp01(max_fake)
        else:
            label = "NO_SYNTHETIC_INDICATOR"
            confidence = clamp01(max_fake or 0.0)

        result.label = label
        result.confidence = round(confidence, 4) if confidence is not None else None
        result.warnings = warnings
        result.outputs = {
            "faces": len(faces),
            "max_fake_score": round(max_fake, 4) if max_fake is not None else None,
            "face_scores": face_scores,
            "ela_mean": round(ela_mean, 3),
            "ela_p95": round(ela_p95, 3),
            "exif": exif,
            "thresholds": {
                "synthetic": settings.deepfake_threshold,
                "inconclusive": settings.deepfake_inconclusive,
            },
        }

    return result
