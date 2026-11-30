"""Enroll one consenting subject's face and voice for the demo identity flow.

This is enrollment, not training: it stores averaged ArcFace and ECAPA
embeddings from reference media so the API can perform 1:1 verification. It
never creates a gallery and never accepts case evidence as input.

Layout::

    backend/identity/incoming/
      CONSENT.json
      profile.json
      face/*.jpg|png|webp|mp4|avi|mov|mkv
      voice/*.wav|mp3|m4a|flac|ogg|opus|mp4|avi|mov|mkv

Run::

    backend\\.venv\\Scripts\\python.exe backend\\scripts\\enroll_identity.py
"""

from __future__ import annotations

import json, sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.config import settings  # noqa: E402
from app.pipelines.face_detect import detect_faces, embedding  # noqa: E402
from app.security import sha256_file  # noqa: E402
from app.speaker import PROVENANCE as VOICE_PROVENANCE  # noqa: E402
from app.speaker import embed_file as voice_embedding  # noqa: E402

INCOMING = settings.identity_dir / "incoming"
OUT = settings.identity_dir / "enrolled"
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}
AUDIO_EXT = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".opus"}
# Video samples may contribute both face frames and a speaker embedding.
VIDEO_EXT = {".mp4", ".avi", ".mov", ".mkv"}
DISCLAIMER = (
    "DEMO PROFILE — self-declared data for an opt-in demonstration. "
    "This is NOT an official criminal record and NOT a police database result."
)


def utcnow() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def load_json(path: Path) -> dict:
    if not path.exists():
        raise ValueError(f"missing required file: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path}: invalid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"{path}: expected a JSON object")
    return payload


def _vectors_from_frames(frames, label: str) -> tuple[list[np.ndarray], int]:
    """Embed single-face frames; skip and count frames with no face or many faces.

    A group photo is not used for enrollment: the detector cannot know which
    face belongs to the enrolling subject, so guessing would risk enrolling the
    wrong person.
    """
    vectors: list[np.ndarray] = []
    skipped = 0
    for image in frames:
        faces = detect_faces(image, max_faces=5)
        if len(faces) != 1:
            skipped += 1
            continue
        vector = embedding(faces[0])
        if vector is None:
            skipped += 1
            continue
        vectors.append(vector)
    return vectors, skipped


def enrol_faces() -> tuple[np.ndarray, list[dict], list[str]]:
    folder = INCOMING / "face"
    if not folder.is_dir():
        raise ValueError(f"{folder} is missing")
    images = sorted(p for p in folder.iterdir() if p.suffix.lower() in IMAGE_EXT)
    videos = sorted(p for p in folder.iterdir() if p.suffix.lower() in VIDEO_EXT)
    if len(images) + len(videos) < 3:
        raise ValueError(
            f"need at least 3 face reference files (images or video samples), "
            f"found {len(images)} images and {len(videos)} videos"
        )

    import cv2

    vectors: list[np.ndarray] = []
    provenance: list[dict] = []
    warnings: list[str] = []
    for path in images:
        image = cv2.imread(str(path))
        if image is None:
            warnings.append(f"{path.name}: could not decode; skipped")
            continue
        found, skipped = _vectors_from_frames([image], path.name)
        if skipped:
            warnings.append(f"{path.name}: {skipped} image(s) without exactly one face; skipped")
        if not found:
            continue
        vectors.extend(found)
        provenance.append(
            {"path": f"face/{path.name}", "sha256": sha256_file(path), "bytes": path.stat().st_size}
        )

    if videos:
        from app.pipelines.video_scan import _sample

        for path in videos:
            sampled = _sample(path, settings.video_max_frames, settings.video_max_seconds)
            found, skipped = _vectors_from_frames([frame for _t, frame in sampled], path.name)
            if skipped:
                warnings.append(f"{path.name}: {skipped} sampled frame(s) skipped (no unique face)")
            if not found:
                warnings.append(f"{path.name}: no usable face in sampled frames; skipped")
                continue
            vectors.extend(found)
            provenance.append(
                {"path": f"face/{path.name}", "sha256": sha256_file(path),
                 "bytes": path.stat().st_size, "face_frames": len(found)}
            )

    if len(vectors) < 3:
        raise ValueError(
            f"only {len(vectors)} usable single-face reference(s); need at least 3. "
            "Provide images containing exactly your face, not group photos."
        )

    matrix = np.stack(vectors)
    mean = matrix.mean(axis=0)
    mean = mean / np.linalg.norm(mean)
    # Reject a set that looks like two different people.
    similarities = matrix @ mean
    if float(similarities.min()) < 0.30:
        raise ValueError(
            "face references are inconsistent with a single subject; check for "
            "another person's image"
        )
    return mean.astype(np.float32), provenance, warnings


def enrol_voice() -> tuple[np.ndarray, list[dict]]:
    folder = INCOMING / "voice"
    if not folder.is_dir():
        raise ValueError(f"{folder} is missing")
    paths = sorted(
        p for p in folder.iterdir()
        if p.suffix.lower() in AUDIO_EXT or p.suffix.lower() in VIDEO_EXT
    )
    if len(paths) < 2:
        raise ValueError(f"need at least 2 voice clips or videos, found {len(paths)}")

    vectors: list[np.ndarray] = []
    provenance: list[dict] = []
    for path in paths:
        vector = voice_embedding(path)
        vectors.append(vector)
        provenance.append(
            {"path": f"voice/{path.name}", "sha256": sha256_file(path), "bytes": path.stat().st_size}
        )
    matrix = np.stack(vectors)
    mean = matrix.mean(axis=0)
    mean = mean / np.linalg.norm(mean)
    similarities = matrix @ mean
    if float(similarities.min()) < 0.40:
        raise ValueError(
            "voice references are inconsistent with a single speaker; check for "
            "another person's recording"
        )
    return mean.astype(np.float32), provenance


def main() -> int:
    consent = load_json(INCOMING / "CONSENT.json")
    if consent.get("consent_given") is not True:
        raise ValueError("CONSENT.json must set consent_given: true")
    if consent.get("subject") != "self":
        raise ValueError("CONSENT.json subject must be 'self'")
    if "demo" not in str(consent.get("purpose", "")).lower():
        raise ValueError("CONSENT.json purpose must state demonstration use")

    profile = load_json(INCOMING / "profile.json")
    name = str(profile.get("display_name", "")).strip()
    if not name:
        raise ValueError("profile.json needs a non-empty display_name")

    face_vector, face_sources, face_warnings = enrol_faces()
    voice_vector, voice_sources = enrol_voice()

    OUT.mkdir(parents=True, exist_ok=True)
    np.save(OUT / "face_embedding.npy", face_vector)
    np.save(OUT / "voice_embedding.npy", voice_vector)

    identity = {
        "subject_id": "demo-self-enrolled-01",
        "display_name": name,
        "details": profile.get("details", {}),
        "disclaimer": DISCLAIMER,
        "consent": consent,
        "created_at": utcnow(),
        "provenance": {
            "face": "pretrained:insightface/buffalo_l-arcface-r50",
            "voice": VOICE_PROVENANCE,
            "method": "1:1 cosine against averaged enrolled embedding; no gallery",
        },
        "thresholds": {
            "face_match": settings.identity_face_match,
            "face_inconclusive": settings.identity_face_inconclusive,
            "voice_match": settings.identity_voice_match,
            "voice_inconclusive": settings.identity_voice_inconclusive,
        },
    }
    (OUT / "identity.json").write_text(
        json.dumps(identity, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    manifest = {
        "created_at": utcnow(),
        "face_sources": face_sources,
        "voice_sources": voice_sources,
        "face_dim": int(face_vector.shape[0]),
        "voice_dim": int(voice_vector.shape[0]),
        "skipped_reference_warnings": face_warnings,
        "warning": (
            "Consented demonstration enrollment. Originals are immutable and "
            "stored outside the evidence vault. Not case evidence."
        ),
    }
    (OUT / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Enrolled {name}")
    print(f"  face: {len(face_sources)} images -> {face_vector.shape[0]}D")
    print(f"  voice: {len(voice_sources)} clips -> {voice_vector.shape[0]}D")
    for warning in face_warnings:
        print(f"  skipped: {warning}")
    print(f"  output: {OUT}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ValueError as exc:
        print(f"ENROLLMENT REFUSED: {exc}")
        sys.exit(1)
