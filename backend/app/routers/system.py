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
from ..db import database_label
from ..deps import get_current_user, get_db
from ..models import User
from ..schemas import DeploymentOut, HealthOut, ModelOut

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
        "module": "action_scan",
        "name": "optical-flow-motion-cues + yolov8n-coco",
        "provenance": "heuristic; pretrained",
        "notes": (
            "Heuristic motion and co-occurrence cues from sampled frames. "
            "Not action recognition, not intent assessment."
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
    {
        "module": "scene_describe",
        "name": "blip-image-captioning-base",
        "provenance": "pretrained:Salesforce/blip-image-captioning-base@bsd-3-clause",
        "notes": "Local English captions for images and sampled video frames.",
    },
    {
        "module": "scene_3d",
        "name": "yolov8n-coco + ground-plane-heuristic",
        "provenance": "pretrained; heuristic:monocular-layout-v1",
        "notes": "Coarse relative layout, not photogrammetry or measurement.",
    },
    {
        "module": "text_scan",
        "name": "qwen2.5-0.5b-instruct + deterministic-extractor",
        "provenance": "pretrained:Qwen/Qwen2.5-0.5B-Instruct@apache-2.0",
        "notes": "Pasted-note summarisation and pattern extraction, fully local.",
    },
    {
        "module": "forensic_timeline",
        "name": "deterministic-case-timeline",
        "provenance": "deterministic:case-result-index-v1",
        "notes": "Case-wide ordering of completed results; proximity is a lead only.",
    },
    {
        "module": "evidence_fusion",
        "name": "deterministic-fusion + qwen2.5-0.5b-instruct",
        "provenance": "deterministic; pretrained:Qwen/Qwen2.5-0.5B-Instruct@apache-2.0",
        "notes": "Cross-modal brief; never merges identities or infers causation.",
    },
]


def _measured_latency() -> dict[str, int]:
    path = Path(settings.weights_dir) / "model_validation.json"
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
        "scene_describe": ("caption", "latency_ms"),
        "scene_3d": ("yolo", "infer_ms"),
        "text_scan": ("chat", "latency_ms"),
        "evidence_fusion": ("chat", "latency_ms"),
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
        "blip_caption": root / "hf" / "models--Salesforce--blip-image-captioning-base",
        "qwen_chat": root / "hf" / "models--Qwen--Qwen2.5-0.5B-Instruct",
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


@router.get("/system/deployment", response_model=DeploymentOut)
def deployment(_user: User = Depends(get_current_user)) -> DeploymentOut:
    """Runtime scale information for deployment planning and health checks."""
    counters = worker.stats()
    distributed = worker.distributed()
    return DeploymentOut(
        configured_workers=max(1, settings.worker_threads),
        active_workers=worker.active_workers(),
        queue_capacity=settings.queue_max,
        queue_depth=worker.depth(),
        completed=counters.get("completed", 0),
        failed=counters.get("failed", 0),
        model_locks=worker.module_locks(),
        mode="distributed" if distributed else "local",
        broker=worker.broker_label(),
        database=database_label(),
        worker_id=settings.worker_id,
        shared_vault=Path(settings.vault_dir).exists(),
        disclaimer=(
            "CPU-only inference. Distributed mode uses Postgres for custody and "
            "Redis Streams for job notifications across replicas; running jobs "
            "are requeued after worker recovery."
            if distributed
            else "CPU-only local single-process mode; multi-instance deployment "
            "requires Postgres and Redis."
        ),
    )
