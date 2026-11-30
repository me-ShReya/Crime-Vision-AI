"""Opt-in 1:1 identity verification against one consented demo enrollment.

This module answers "does this media match the enrolled subject?", not "who is
this person?". There is no gallery and no 1:N search. Face and voice are
analysed independently and reported separately; the profile is released only
when both applicable channels verify.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .. import speaker
from ..config import settings
from .base import ModuleResult, clamp01, stopwatch
from .context import PipelineContext
from .face_detect import detect_faces, embedding

MODEL_NAME = "arcface-r50+ecapa-tdnn-1v1"
PROVENANCE = "enrolled:1v1-demo-consented"

LIMITATIONS = [
    "One-to-one verification against a single consented enrollment only; no "
    "gallery, no watchlist, no 1:N search.",
    "The displayed profile is self-declared demonstration data, not an official "
    "criminal record or police database result.",
    "Face similarity is not proof of identity; pose, lighting and occlusion "
    "affect the score.",
    "Speaker similarity is not proof of identity; noise, codecs and imitation "
    "affect the score.",
    "Thresholds are demonstration settings, not calibrated forensic thresholds.",
]

VERIFIED = "IDENTITY_VERIFIED"
NOT_VERIFIED = "IDENTITY_NOT_VERIFIED"
INCONCLUSIVE = "IDENTITY_INCONCLUSIVE"

_enrollment: dict | None = None
_face_vector: np.ndarray | None = None
_voice_vector: np.ndarray | None = None


def _load_enrollment():
    global _enrollment, _face_vector, _voice_vector
    root = settings.identity_dir / "enrolled"
    identity_path = root / "identity.json"
    if not identity_path.exists():
        return None, None, None
    if _enrollment is None:
        _enrollment = json.loads(identity_path.read_text(encoding="utf-8"))
        _face_vector = np.load(root / "face_embedding.npy")
        _voice_vector = np.load(root / "voice_embedding.npy")
    return _enrollment, _face_vector, _voice_vector


def _status(score: float | None, match: float, inconclusive: float) -> str:
    if score is None:
        return "NOT_APPLICABLE"
    if score >= match:
        return "MATCH"
    if score >= inconclusive:
        return "INCONCLUSIVE"
    return "NO_MATCH"


def _face_score(ctx: PipelineContext, reference: np.ndarray) -> tuple[float | None, int, str | None]:
    if ctx.modality not in ("IMAGE", "VIDEO"):
        return None, 0, None

    import cv2

    frames: list[np.ndarray] = []
    if ctx.modality == "IMAGE":
        image = cv2.imread(str(ctx.path))
        if image is None:
            return None, 0, "image could not be decoded"
        frames = [image]
    else:
        from .video_scan import _sample

        sampled = _sample(ctx.path, settings.video_max_frames, settings.video_max_seconds)
        frames = [frame for _t, frame in sampled]
        if not frames:
            return None, 0, "no video frames could be decoded"

    scores: list[float] = []
    face_counts: list[int] = []
    for frame in frames:
        faces = detect_faces(frame, max_faces=5)
        face_counts.append(len(faces))
        for face in faces:
            vector = embedding(face)
            if vector is None:
                continue
            scores.append(float(np.dot(vector, reference)))

    if not scores:
        return None, max(face_counts, default=0), "no face matching the enrollment was detected"

    best = max(scores)
    warning = None
    if max(face_counts, default=0) > 1:
        warning = (
            "multiple faces in media; each face was compared against the single "
            "enrollment, so an unrelated person cannot unlock the profile"
        )
    return best, max(face_counts, default=0), warning


def _voice_score(ctx: PipelineContext, reference: np.ndarray) -> tuple[float | None, str | None]:
    if ctx.modality not in ("AUDIO", "VIDEO"):
        return None, None
    if not speaker.available():
        return None, "speaker embedding checkpoint is missing"
    try:
        vector = speaker.embed_file(ctx.path)
    except (ValueError, OSError, RuntimeError) as exc:
        return None, f"voice could not be analysed: {exc}"
    return float(np.dot(vector, reference)), None


def run(ctx: PipelineContext) -> ModuleResult:
    result = ModuleResult(
        module="identity_match",
        label="",
        confidence=None,
        model_name=MODEL_NAME,
        provenance=PROVENANCE,
        limitations=list(LIMITATIONS),
    )

    with stopwatch(result):
        identity, face_reference, voice_reference = _load_enrollment()
        if identity is None:
            result.label = INCONCLUSIVE
            result.warnings = [
                "No consented enrollment exists. Run enroll_identity.py first."
            ]
            result.outputs = {"profile_released": False}
            return result

        face_score, face_count, face_warning = _face_score(ctx, face_reference)
        voice_score, voice_warning = _voice_score(ctx, voice_reference)

        face_status = _status(
            face_score,
            settings.identity_face_match,
            settings.identity_face_inconclusive,
        )
        voice_status = _status(
            voice_score,
            settings.identity_voice_match,
            settings.identity_voice_inconclusive,
        )

        statuses = [face_status, voice_status]
        scores = [score for score in (face_score, voice_score) if score is not None]
        applicable = [status for status in statuses if status != "NOT_APPLICABLE"]

        if not applicable:
            label = INCONCLUSIVE
            confidence = None
        elif "NO_MATCH" in applicable:
            label = NOT_VERIFIED
            confidence = min(scores) if scores else None
        elif "INCONCLUSIVE" in applicable:
            label = INCONCLUSIVE
            confidence = min(scores) if scores else None
        else:
            label = VERIFIED
            confidence = min(scores)

        profile_released = label == VERIFIED
        result.label = label
        result.confidence = round(clamp01(confidence), 4) if confidence is not None else None
        result.outputs = {
            "subject_id": identity["subject_id"],
            "profile_released": profile_released,
            "profile": (
                {
                    "display_name": identity["display_name"],
                    "details": identity.get("details", {}),
                    "disclaimer": identity.get("disclaimer", ""),
                }
                if profile_released
                else None
            ),
            "analyses": {
                "face": {
                    "status": face_status,
                    "score": round(face_score, 4) if face_score is not None else None,
                    "match_threshold": settings.identity_face_match,
                    "inconclusive_threshold": settings.identity_face_inconclusive,
                    "faces_detected": face_count,
                },
                "voice": {
                    "status": voice_status,
                    "score": round(voice_score, 4) if voice_score is not None else None,
                    "match_threshold": settings.identity_voice_match,
                    "inconclusive_threshold": settings.identity_voice_inconclusive,
                },
            },
            "method": "1:1 cosine against one consented enrollment; no gallery",
        }
        warnings = [w for w in (face_warning, voice_warning) if w]
        if not applicable:
            warnings.append("No face or voice channel was applicable to this media.")
        result.warnings = warnings

    return result
