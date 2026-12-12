"""Application settings.

All paths are resolved relative to the backend package so the app runs
identically from any working directory.
"""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

APP_DIR = Path(__file__).resolve().parent
BACKEND_DIR = APP_DIR.parent
PROJECT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_prefix="CV_",
        extra="ignore",
    )

    app_name: str = "Crime Vision AI"
    api_prefix: str = "/api"

    # replay = serve precomputed fixtures; live = run real inference
    demo_mode: str = "live"

    db_path: Path = BACKEND_DIR / "crime_vision.db"
    # When set, this is the system of record. Postgres is the supported
    # multi-instance backend; SQLite remains the local-development default.
    database_url: str | None = None
    # Redis Streams carries job notifications. The database remains the source
    # of truth, so a missing Redis service degrades to slower polling rather
    # than losing work.
    redis_url: str | None = None
    redis_stream: str = "crimevision.jobs"
    redis_group: str = "crimevision-workers"
    deployment_mode: str = "local"  # local | distributed
    worker_enabled: bool = True
    worker_id: str = "local"
    replicas: int = 1
    weights_dir: Path = BACKEND_DIR / "weights"
    vault_dir: Path = BACKEND_DIR / "evidence_vault"
    fixtures_dir: Path = BACKEND_DIR / "fixtures"
    # Offline training sets, never served by the API. See datasets/README.md.
    datasets_dir: Path = BACKEND_DIR / "datasets"
    # Opt-in, consented demo identity enrollment. Never case evidence.
    identity_dir: Path = BACKEND_DIR / "identity"

    # --- ingest limits ---
    max_upload_bytes: int = 25 * 1024 * 1024
    allowed_mime: set[str] = {
        "image/jpeg",
        "image/png",
        "image/webp",
        "video/mp4",
        "video/quicktime",
        "audio/wav",
        "audio/x-wav",
        "audio/mpeg",
        "audio/mp4",
        "audio/ogg",
        "text/csv",
        "application/vnd.ms-excel",
        "text/plain",
    }

    # --- module caps ---
    video_max_seconds: int = 60
    video_max_frames: int = 12
    audio_max_seconds: int = 120
    text_max_chars: int = 20000
    chat_max_history_chars: int = 12000
    cctv_max_frames_per_batch: int = 4

    # --- model selection ---
    # Chosen by backend/scripts/pick_deepfake_model.py: 4/4 on the fixture set
    # (both synthetic portraits flagged, both real photographs not), 334 ms
    # median on CPU. Face-swap detectors were tested and rejected because
    # StyleGAN portraits do not carry face-swap artefacts.
    deepfake_model: str = "CodyNeo/glass_fine_tuned_deepfake_detection"
    insightface_pack: str = "buffalo_l"
    whisper_model: str = "base"
    whisper_compute: str = "int8"
    yolo_weights: str = "yolov8n.pt"
    # Small local checkpoints, provisioned once by Day 0. No cloud calls at
    # runtime. BLIP captions are English-only; Qwen chat covers 29+ languages.
    caption_model: str = "Salesforce/blip-image-captioning-base"
    chat_model: str = "Qwen/Qwen2.5-0.5B-Instruct"
    caption_max_tokens: int = 40
    chat_max_tokens: int = 256

    # --- thresholds (calibrated on Day 0) ---
    # Measured: synthetic 0.951 / 0.974, real 0.359 / 0.467. The band between
    # 0.50 and 0.70 is reported as inconclusive rather than forced to a verdict.
    deepfake_threshold: float = 0.70
    deepfake_inconclusive: float = 0.50
    face_match_threshold: float = 0.50
    face_inconclusive: float = 0.35
    yolo_conf: float = 0.45
    # Research-only weapon detector. Not calibrated for forensic use; kept
    # separate so it can be tightened without changing COCO behaviour.
    weapon_conf: float = 0.50
    # Deployment setting chosen by eval_weapon_detector.py: 512 px with
    # flip/scale TTA measured mAP50 0.710 vs 0.658 at the training size (416),
    # at ~132 ms/frame on this CPU. The gate still comes from metrics.json.
    weapon_imgsz: int = 512
    weapon_augment: bool = True
    # Demo identity enrollment: 1:1 against one consented subject.
    # Face reuses the ArcFace scale; voice uses official SpeechBrain ECAPA.
    # Measured on the enrolled subject's own references with leave-one-out:
    # face 0.754-0.809, voice 0.622-0.739; unrelated faces -0.03 to 0.00,
    # unrelated speech 0.03-0.15. These are demonstration thresholds, not
    # calibrated forensic thresholds.
    identity_face_match: float = 0.50
    identity_face_inconclusive: float = 0.35
    identity_voice_match: float = 0.50
    identity_voice_inconclusive: float = 0.35
    spectral_anomaly_threshold: float = 0.65

    # --- jobs ---
    module_timeouts: dict[str, int] = {
        "image_verify": 180,
        "face_match": 180,
        "video_scan": 300,
        "action_scan": 300,
        "audio_scan": 300,
        "genetic_screen": 60,
        "identity_match": 180,
        "scene_describe": 300,
        "scene_3d": 300,
        "text_scan": 240,
        "forensic_timeline": 180,
        "evidence_fusion": 300,
    }
    queue_max: int = 8
    # Scale-out knob. Each worker thread can run a different module in
    # parallel; calls into the same model are serialised by a per-module lock.
    worker_threads: int = 1

    # --- auth ---
    jwt_expiry_hours: int = 8
    jwt_secret: str = "change-me-to-a-unique-32-byte-secret"


settings = Settings()

# Ensure runtime directories exist without failing on read-only deploys.
for _path in (
    settings.weights_dir,
    settings.vault_dir,
    settings.datasets_dir,
    settings.identity_dir,
):
    try:
        _path.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
