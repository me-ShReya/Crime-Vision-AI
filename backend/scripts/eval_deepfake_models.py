"""Compare candidate deepfake checkpoints on known-synthetic and known-real images.

The Day 0 gate showed that the first-choice checkpoint labels a genuine StyleGAN
face as "Real" with 0.99 confidence. That is disqualifying for a demo whose
whole point is flagging synthetic portraits, so this script measures the
alternatives on the same fixed image set and records the result.

Images (all public domain or CC, none of a real person):
    gan_face.jpg     StyleGAN man
    gan_face_b.jpg   StyleGAN woman
    gan_face_c.jpg   StyleGAN boy
    painting.jpg     photograph of a Renaissance painting
    real_photo.jpg   photograph of two cats

Usage:
    backend\\.venv\\Scripts\\python.exe backend\\scripts\\eval_deepfake_models.py
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
MEDIA = BACKEND / "fixtures" / "media"
WEIGHTS = BACKEND / "weights"

CANDIDATES = [
    "prithivMLmods/open-deepfake-detection",
    "Wvolf/ViT_Deepfake_Detection",
    "CodyNeo/glass_fine_tuned_deepfake_detection",
]

IMAGES = {
    "gan_face.jpg": "synthetic",
    "gan_face_b.jpg": "synthetic",
    "gan_face_c.jpg": "synthetic",
    "painting.jpg": "real",
    "real_photo.jpg": "real",
}


def main() -> int:
    import cv2
    import torch
    from transformers import AutoImageProcessor, AutoModelForImageClassification

    results: dict[str, dict] = {}

    for name in CANDIDATES:
        print(f"\n=== {name} ===")
        try:
            processor = AutoImageProcessor.from_pretrained(
                name, cache_dir=str(WEIGHTS / "hf")
            )
            model = AutoModelForImageClassification.from_pretrained(
                name, cache_dir=str(WEIGHTS / "hf")
            )
            model.eval()
        except Exception as exc:  # noqa: BLE001
            print(f"  load failed: {type(exc).__name__}: {exc}")
            results[name] = {"error": f"{type(exc).__name__}: {exc}"}
            continue

        labels = {int(k): v for k, v in model.config.id2label.items()}
        print(f"  labels: {labels}")
        entry: dict = {"labels": {str(k): v for k, v in labels.items()}, "images": {}}

        for filename, truth in IMAGES.items():
            frame = cv2.imread(str(MEDIA / filename))
            if frame is None:
                continue
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            inputs = processor(images=rgb, return_tensors="pt")
            started = time.perf_counter()
            with torch.no_grad():
                logits = model(**inputs).logits[0]
            elapsed = int((time.perf_counter() - started) * 1000)
            probs = torch.softmax(logits, dim=-1).tolist()
            entry["images"][filename] = {
                "truth": truth,
                "probs": {labels[i]: round(float(p), 4) for i, p in enumerate(probs)},
                "latency_ms": elapsed,
            }
            print(f"  {filename:<16} {truth:<10} {entry['images'][filename]['probs']}")

        results[name] = entry

    out = WEIGHTS / "deepfake_eval.json"
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nwritten: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
