"""Download the official SpeechBrain ECAPA speaker checkpoint (online, once).

Runtime is offline; this script is only for provisioning a fresh checkout.
Files land in ``backend/weights/speaker/speechbrain_ecapa`` and are git-ignored.

    backend\\.venv\\Scripts\\python.exe backend\\scripts\\download_speaker_checkpoint.py
"""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app import speaker  # noqa: E402

REPO = "speechbrain/spkrec-ecapa-voxceleb"


def main() -> int:
    from huggingface_hub import hf_hub_download

    speaker.MODEL_DIR.mkdir(parents=True, exist_ok=True)
    for name in speaker.REQUIRED_FILES:
        path = hf_hub_download(REPO, name, local_dir=str(speaker.MODEL_DIR))
        print(f"{name}: {Path(path).stat().st_size} bytes")
    print(f"checkpoint: {speaker.MODEL_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
