"""Measure identity separation on the real enrollment and write a report.

Computes leave-one-out same-subject scores for the enrolled face images and
voice clips, plus cross-subject scores against synthetic faces and unrelated
speech. Writes ``backend/identity/CALIBRATION.md`` with aggregate scores only:
no images, audio, embeddings or filenames are written.

    backend\\.venv\\Scripts\\python.exe backend\\scripts\\calibrate_identity.py
"""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import numpy as np

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.config import settings  # noqa: E402
from app.pipelines.face_detect import detect_faces, embedding  # noqa: E402
from app.speaker import embed_file  # noqa: E402

IDENTITY = settings.identity_dir
INCOMING = IDENTITY / "incoming"
ENROLLED = IDENTITY / "enrolled"
REPORT = IDENTITY / "CALIBRATION.md"


def unit(vector: np.ndarray) -> np.ndarray:
    return vector / np.linalg.norm(vector)


def loo(vectors: list[np.ndarray]) -> list[float]:
    scores = []
    for index, vector in enumerate(vectors):
        others = [v for i, v in enumerate(vectors) if i != index]
        scores.append(float(np.dot(vector, unit(np.mean(others, axis=0)))))
    return scores


def face_vector(path: Path) -> np.ndarray | None:
    import cv2

    image = cv2.imread(str(path))
    if image is None:
        return None
    faces = detect_faces(image, max_faces=5)
    if len(faces) != 1:
        return None
    return embedding(faces[0])


def stats(scores: list[float]) -> dict[str, float]:
    return {
        "min": round(min(scores), 3),
        "mean": round(float(np.mean(scores)), 3),
        "max": round(max(scores), 3),
    }


def main() -> int:
    manifest = json.loads((ENROLLED / "manifest.json").read_text(encoding="utf-8"))
    face_mean = np.load(ENROLLED / "face_embedding.npy")

    face_vectors = []
    for entry in manifest["face_sources"]:
        vector = face_vector(INCOMING / entry["path"])
        if vector is not None:
            face_vectors.append(vector)
    face_same = loo(face_vectors)

    face_cross = []
    for name in ("gan_face.jpg", "gan_face_variant.jpg", "gan_face_b.jpg"):
        path = settings.fixtures_dir / "media" / name
        vector = face_vector(path) if path.exists() else None
        if vector is not None:
            face_cross.append(float(np.dot(vector, face_mean)))

    voice_vectors = [
        embed_file(INCOMING / entry["path"]) for entry in manifest["voice_sources"]
    ]
    voice_same = loo(voice_vectors)
    voice_mean = np.load(ENROLLED / "voice_embedding.npy")
    voice_cross = []
    for path in (
        settings.weights_dir / "speaker" / "examples" / "example1.wav",
        settings.weights_dir / "speaker" / "examples" / "example2.flac",
        settings.fixtures_dir / "media" / "interview.wav",
    ):
        if path.exists():
            voice_cross.append(float(np.dot(embed_file(path), voice_mean)))

    lines = [
        "# Identity calibration (demonstration only)",
        "",
        f"Generated {date.today().isoformat()} from the current consented enrollment.",
        "Scores only; no media, embeddings or filenames are stored here.",
        "",
        "## Face (ArcFace R50)",
        "",
        "| Set | Min | Mean | Max |",
        "|---|---|---|---|",
        f"| Same subject (leave-one-out) | {stats(face_same)['min']} | "
        f"{stats(face_same)['mean']} | {stats(face_same)['max']} |",
        f"| Synthetic unrelated faces | {min(face_cross):.3f} | "
        f"{np.mean(face_cross):.3f} | {max(face_cross):.3f} |",
        "",
        f"Thresholds: match **{settings.identity_face_match:.2f}**, "
        f"inconclusive **{settings.identity_face_inconclusive:.2f}**.",
        "",
        "## Voice (SpeechBrain ECAPA-TDNN)",
        "",
        "| Set | Min | Mean | Max |",
        "|---|---|---|---|",
        f"| Same subject (leave-one-out) | {stats(voice_same)['min']} | "
        f"{stats(voice_same)['mean']} | {stats(voice_same)['max']} |",
        f"| Unrelated speakers | {min(voice_cross):.3f} | "
        f"{np.mean(voice_cross):.3f} | {max(voice_cross):.3f} |",
        "",
        f"Thresholds: match **{settings.identity_voice_match:.2f}**, "
        f"inconclusive **{settings.identity_voice_inconclusive:.2f}**.",
        "",
        "## Limits",
        "",
        "- Same-subject scores come from leave-one-out over a handful of",
        "  compressed WhatsApp references; this is a demonstration calibration,",
        "  not a forensic validation.",
        "- Unrelated faces are synthetic StyleGAN portraits. Unrelated speech is",
        "  two public SpeechBrain examples and one synthetic SAPI voice; it is",
        "  not a representative impostor cohort.",
        "- Every score is reported as decision support. A match is not proof of",
        "  identity and a non-match is not proof of impersonation.",
        "",
        "## Rejected model",
        "",
        "An ONNX conversion of the same ECAPA checkpoint was rejected: its",
        "embeddings were nearly orthogonal to the official model and unrelated",
        "speakers scored up to 0.87, which would have produced false accepts.",
        "",
    ]
    REPORT.write_text("\n".join(lines), encoding="utf-8")

    print(f"face same : {stats(face_same)}")
    print(f"face cross: {min(face_cross):.3f}..{max(face_cross):.3f}")
    print(f"voice same: {stats(voice_same)}")
    print(f"voice cross: {min(voice_cross):.3f}..{max(voice_cross):.3f}")
    print(f"wrote {REPORT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
