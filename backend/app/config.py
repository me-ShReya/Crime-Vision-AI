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
    weights_dir: Path = BACKEND_DIR / "weights"
    vault_dir: Path = BACKEND_DIR / "evidence_vault"
    fixtures_dir: Path = BACKEND_DIR / "fixtures"
    # Offline training sets, never served by the API. See datasets/README.md.
    datasets_dir: Path = BACKEND_DIR / "datasets"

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
        "text/csv",
        "application/vnd.ms-excel",
    }

    # --- module caps ---
    video_max_seconds: int = 60
    video_max_frames: int = 12
    audio_max_seconds: int = 120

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

    # --- thresholds (calibrated on Day 0) ---
    # Measured: synthetic 0.951 / 0.974, real 0.359 / 0.467. The band between
    # 0.50 and 0.70 is reported as inconclusive rather than forced to a verdict.
    deepfake_threshold: float = 0.70
    deepfake_inconclusive: float = 0.50
    face_match_threshold: float = 0.50
    face_inconclusive: float = 0.35
    yolo_conf: float = 0.45
    spectral_anomaly_threshold: float = 0.65

    # --- jobs ---
    module_timeouts: dict[str, int] = {
        "image_verify": 180,
        "face_match": 180,
        "video_scan": 300,
        "audio_scan": 300,
        "genetic_screen": 60,
    }
    queue_max: int = 8

    # --- auth ---
    jwt_expiry_hours: int = 8
    jwt_secret: str = "change-me-in-env"


settings = Settings()

# Ensure runtime directories exist without failing on read-only deploys.
for _path in (settings.weights_dir, settings.vault_dir, settings.datasets_dir):
    try:
        _path.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
