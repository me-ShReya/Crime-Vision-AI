"""Shared face detection.

One SCRFD detector serves both image_verify and face_match so every module
sees identical crops. Models are loaded once and kept resident; the total
footprint is small enough that eviction would only add latency.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from ..config import settings

_app: Any | None = None


def _instance() -> Any:
    global _app
    if _app is None:
        from insightface.app import FaceAnalysis

        app = FaceAnalysis(
            name=settings.insightface_pack,
            root=str(settings.weights_dir),
            providers=["CPUExecutionProvider"],
        )
        # ctx_id=-1 selects CPU; det_size trades recall for speed.
        app.prepare(ctx_id=-1, det_size=(640, 640))
        _app = app
    return _app


def detect_faces(image_bgr: np.ndarray, max_faces: int = 3) -> list[Any]:
    """Return faces ordered by descending bounding-box area."""
    if image_bgr is None or image_bgr.size == 0:
        return []
    faces = _instance().get(image_bgr)
    faces.sort(
        key=lambda f: float((f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1])),
        reverse=True,
    )
    return faces[:max_faces]


def face_area(face: Any) -> float:
    x1, y1, x2, y2 = face.bbox
    return float(max(0.0, x2 - x1) * max(0.0, y2 - y1))


def crop_face(
    image_bgr: np.ndarray,
    face: Any,
    size: int = 224,
    margin: float = 0.35,
) -> np.ndarray:
    """Crop a face with proportional margin and resize to a square."""
    import cv2

    height, width = image_bgr.shape[:2]
    x1, y1, x2, y2 = (float(v) for v in face.bbox)
    box_w, box_h = x2 - x1, y2 - y1

    pad_x = int(box_w * margin)
    pad_y = int(box_h * margin)

    left = max(0, int(x1) - pad_x)
    top = max(0, int(y1) - pad_y)
    right = min(width, int(x2) + pad_x)
    bottom = min(height, int(y2) + pad_y)

    crop = image_bgr[top:bottom, left:right]
    if crop.size == 0:
        crop = image_bgr
    return cv2.resize(crop, (size, size), interpolation=cv2.INTER_LINEAR)


def embedding(face: Any) -> np.ndarray | None:
    """L2-normalised 512-D ArcFace embedding, or None when unavailable."""
    vector = getattr(face, "normed_embedding", None)
    if vector is None:
        vector = getattr(face, "embedding", None)
    if vector is None:
        return None
    vector = np.asarray(vector, dtype=np.float32)
    norm = float(np.linalg.norm(vector))
    if norm == 0.0:
        return None
    return vector / norm
