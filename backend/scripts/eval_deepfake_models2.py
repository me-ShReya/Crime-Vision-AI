"""Second round: AI-generated-image detectors rather than face-swap detectors.

Round one showed that face-swap checkpoints (trained on FaceForensics-style
manipulations) do not flag StyleGAN portraits, because StyleGAN leaves different
artefacts. The demo fixtures are StyleGAN faces, so the honest task is
"AI-generated image detection", and the checkpoint must be trained for that.

Usage:
    backend\\.venv\\Scripts\\python.exe backend\\scripts\\eval_deepfake_models2.py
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
    "dima806/ai_vs_real_image_detection",
    "Ateeqq/ai-vs-human-image-detector",
    "prithivMLmods/Deep-Fake-Detector-v2-Model",
]

IMAGES = {
    "gan_face.jpg": "synthetic",
    "gan_face_b.jpg": "synthetic",
    "gan_face_c.jpg": "synthetic",
    "real_photo.jpg": "real",
    "carpark_a.jpg": "real",
}

SYNTHETIC_HINTS = ("fake", "artificial", "ai", "synthetic", "generated", "deepfake")


def synthetic_index(labels: dict[int, str]) -> int | None:
    for index, name in labels.items():
        lowered = name.strip().lower()
        if any(hint in lowered for hint in SYNTHETIC_HINTS) and "real" not in lowered:
            return index
    return None


def main() -> int:
    import cv2
    import torch
    from transformers import AutoImageProcessor, AutoModelForImageClassification

    results: dict[str, dict] = {}

    for name in CANDIDATES:
        print(f"\n=== {name} ===", flush=True)
        try:
            processor = AutoImageProcessor.from_pretrained(
                name, cache_dir=str(WEIGHTS / "hf")
            )
            model = AutoModelForImageClassification.from_pretrained(
                name, cache_dir=str(WEIGHTS / "hf")
            )
            model.eval()
        except Exception as exc:  # noqa: BLE001
            print(f"  load failed: {type(exc).__name__}: {exc}", flush=True)
            results[name] = {"error": f"{type(exc).__name__}: {exc}"}
            continue

        labels = {int(k): v for k, v in model.config.id2label.items()}
        positive = synthetic_index(labels)
        print(f"  labels={labels} synthetic_index={positive}", flush=True)
        entry: dict = {
            "labels": {str(k): v for k, v in labels.items()},
            "synthetic_index": positive,
            "images": {},
        }

        for filename, truth in IMAGES.items():
            path = MEDIA / filename
            frame = cv2.imread(str(path))
            if frame is None:
                print(f"  missing {filename}", flush=True)
                continue
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            inputs = processor(images=rgb, return_tensors="pt")
            started = time.perf_counter()
            with torch.no_grad():
                logits = model(**inputs).logits[0]
            elapsed = int((time.perf_counter() - started) * 1000)
            probs = torch.softmax(logits, dim=-1).tolist()
            score = float(probs[positive]) if positive is not None else None
            entry["images"][filename] = {
                "truth": truth,
                "probs": {labels[i]: round(float(p), 4) for i, p in enumerate(probs)},
                "synthetic_score": round(score, 4) if score is not None else None,
                "latency_ms": elapsed,
            }
            print(
                f"  {filename:<16} {truth:<10} synthetic={score:.4f}  {entry['images'][filename]['probs']}",
                flush=True,
            )

        correct = sum(
            1
            for item in entry["images"].values()
            if item["synthetic_score"] is not None
            and ((item["truth"] == "synthetic") == (item["synthetic_score"] >= 0.5))
        )
        entry["correct"] = correct
        entry["total"] = len(entry["images"])
        print(f"  -> {correct}/{entry['total']} correct at 0.5", flush=True)
        results[name] = entry

    out = WEIGHTS / "deepfake_eval_round2.json"
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nwritten: {out}", flush=True)

    ranked = sorted(
        (item for item in results.items() if "correct" in item[1]),
        key=lambda pair: (-pair[1]["correct"], pair[0]),
    )
    print("\nranking (correct, then name):")
    for name, item in ranked:
        print(f"  {item['correct']}/{item['total']}  {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
