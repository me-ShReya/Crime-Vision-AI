"""Health and model-inventory routes."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from .. import __version__, worker
from ..config import settings
from ..deps import get_current_user, get_db
from ..models import User
from ..schemas import HealthOut, ModelOut

router = APIRouter(tags=["system"])

INVENTORY = [
    {
        "module": "image_verify",
        "name": "synthetic-image-classifier",
        "provenance": "pretrained",
        "notes": (
            "AI-generated-image classifier (CodyNeo/glass_fine_tuned_deepfake_detection); "
            "ELA and EXIF are deterministic companions."
        ),
    },
    {
        "module": "face_match",
        "name": "arcface-r50-buffalo_l",
        "provenance": "pretrained",
        "notes": "1:1 verification only; no gallery, no 1:N search.",
    },
    {
        "module": "video_scan",
        "name": "yolov8n-coco",
        "provenance": "pretrained",
        "notes": (
            "12 sampled frames; COCO scissors/baseball bat. Run alongside the "
            "weapon detector when its checkpoint passes the gate."
        ),
    },
    {
        "module": "audio_scan",
        "name": "faster-whisper-base-int8",
        "provenance": "pretrained",
        "notes": "Transcription is a model; the synthetic-speech score is a heuristic.",
    },
    {
        "module": "genetic_screen",
        "name": "hirisplex-s-additive-heuristic",
        "provenance": "heuristic",
        "notes": "Published effect directions, hand-set weights, not the published coefficients.",
    },
    {
        "module": "identity_match",
        "name": "arcface-r50+ecapa-tdnn-1v1",
        "provenance": "enrolled:1v1-demo-consented",
        "notes": (
            "Opt-in 1:1 verification against one consented enrollment. No "
            "gallery, no 1:N search. Profile is self-declared demo data, not "
            "an official criminal record."
        ),
    },
]


def _measured_latency() -> dict[str, int]:
    path = Path(settings.weights_dir) / "day0_gate.json"
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}
    results = payload.get("results", {})
    mapping = {
        "image_verify": ("deepfake", "load_ms"),
        "face_match": ("face", "detect_ms"),
        "video_scan": ("yolo", "infer_ms"),
        "audio_scan": ("whisper", "load_ms"),
        "identity_match": ("speaker", "embed_ms"),
    }
    measured: dict[str, int] = {}
    for module, (section, field) in mapping.items():
        value = results.get(section, {}).get(field)
        if isinstance(value, (int, float)):
            measured[module] = int(value)
    return measured


@router.get("/health", response_model=HealthOut)
def health(db: Session = Depends(get_db)) -> HealthOut:
    database = True
    try:
        db.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        database = False

    vault_writable = False
    try:
        Path(settings.vault_dir).mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=settings.vault_dir, delete=True):
            vault_writable = True
    except OSError:
        vault_writable = False

    return HealthOut(
        status="ok" if database and vault_writable else "degraded",
        database=database,
        vault_writable=vault_writable,
        queue_depth=worker.depth(),
        demo_mode=settings.demo_mode,
        version=__version__,
    )


@router.get("/system/models", response_model=list[ModelOut])
def models(_user: User = Depends(get_current_user)) -> list[ModelOut]:
    measured = _measured_latency()
    items = list(INVENTORY)
    weapon_dir = Path(settings.weights_dir) / "finetuned" / "weapons_v1"
    gate = False
    metrics = weapon_dir / "metrics.json"
    if metrics.exists():
        try:
            gate = bool(json.loads(metrics.read_text(encoding="utf-8")).get("gate", {}).get("passed"))
        except (OSError, ValueError):
            gate = False
    if gate and (weapon_dir / "weights" / "best.pt").exists():
        items.append(
            {
                "module": "video_scan",
                "name": "yolov8n-weapons-v1",
                "provenance": "trained:weapons_v1-research-only-unverified",
                "notes": (
                    "CPU-trained 9-class weapon detector. Research-only: "
                    "unverified licence/consent, not forensically validated. "
                    "Outputs are decision support, never intent assessment."
                ),
            }
        )
    return [
        ModelOut(
            module=item["module"],
            name=item["name"],
            provenance=item["provenance"],
            device="cpu",
            latency_ms=measured.get(item["module"]),
            notes=item["notes"],
        )
        for item in items
    ]


@router.get("/system/weights")
def weights(_user: User = Depends(get_current_user)) -> dict:
    """Report which checkpoints are present, so a demo failure is explainable."""
    root = Path(settings.weights_dir)
    checks = {
        "insightface_buffalo_l": root / "models" / "buffalo_l" / "w600k_r50.onnx",
        "yolov8n": root / "yolov8n.pt",
        "whisper_base": root / "whisper",
        "deepfake_vit": root / "hf",
        "weapons_v1": root / "finetuned" / "weapons_v1",
        "ecapa_speaker": root / "speaker" / "speechbrain_ecapa",
    }
    return {
        name: {
            "present": path.exists(),
            "size_mb": round(
                sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) / 1048576, 1
            )
            if path.exists()
            else 0,
        }
        for name, path in checks.items()
    }
