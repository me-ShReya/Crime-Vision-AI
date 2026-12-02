"""Choose the synthetic-image checkpoint, on the final fixture set.

Round one tested face-swap detectors; round two tested AI-vs-real detectors.
This script is the deciding run: same images, same code path, three shortlisted
checkpoints, and a latency measurement, so the choice can be defended rather
than guessed.

Images:
    gan_face.jpg     StyleGAN portrait (verified synthetic)
    gan_face_b.jpg   StyleGAN portrait (verified synthetic)
    real_photo.jpg   photograph of cats (no face)
    carpark_a.jpg    photograph of a car park (no face)

Usage:
    backend\\.venv\\Scripts\\python.exe backend\\scripts\\pick_deepfake_model.py
"""

from __future__ import annotations

import json
import statistics
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
MEDIA = BACKEND / "fixtures" / "media"
WEIGHTS = BACKEND / "weights"

SHORTLIST = [
    "Ateeqq/ai-vs-human-image-detector",
    "CodyNeo/glass_fine_tuned_deepfake_detection",
    "prithivMLmods/Deep-Fake-Detector-v2-Model",
]

IMAGES = {
    "gan_face.jpg": "synthetic",
    "gan_face_b.jpg": "synthetic",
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

    report: dict[str, dict] = {}

    for name in SHORTLIST:
        print(f"\n=== {name} ===", flush=True)
        entry: dict = {"images": {}}
        try:
            started = time.perf_counter()
            processor = AutoImageProcessor.from_pretrained(
                name, cache_dir=str(WEIGHTS / "hf")
            )
            model = AutoModelForImageClassification.from_pretrained(
                name, cache_dir=str(WEIGHTS / "hf")
            )
            model.eval()
            entry["load_ms"] = int((time.perf_counter() - started) * 1000)
        except Exception as exc:  # noqa: BLE001
            print(f"  load failed: {type(exc).__name__}: {exc}", flush=True)
            report[name] = {"error": f"{type(exc).__name__}: {exc}"}
            continue

        labels = {int(k): v for k, v in model.config.id2label.items()}
        positive = synthetic_index(labels)
        entry["labels"] = {str(k): v for k, v in labels.items()}
        entry["synthetic_index"] = positive
        print(f"  labels={labels} synthetic_index={positive}", flush=True)

        correct = 0
        latencies: list[int] = []
        for filename, truth in IMAGES.items():
            frame = cv2.imread(str(MEDIA / filename))
            if frame is None:
                print(f"  missing {filename}", flush=True)
                continue
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            inputs = processor(images=rgb, return_tensors="pt")
            runs: list[float] = []
            with torch.no_grad():
                for _ in range(3):
                    tick = time.perf_counter()
                    logits = model(**inputs).logits[0]
                    runs.append((time.perf_counter() - tick) * 1000)
            probs = torch.softmax(logits, dim=-1).tolist()
            score = float(probs[positive]) if positive is not None else None
            latency = int(statistics.median(runs))
            latencies.append(latency)
            hit = score is not None and ((truth == "synthetic") == (score >= 0.5))
            correct += int(hit)
            entry["images"][filename] = {
                "truth": truth,
                "synthetic_score": round(score, 4) if score is not None else None,
                "correct": hit,
                "latency_ms": latency,
                "probs": {labels[i]: round(float(p), 4) for i, p in enumerate(probs)},
            }
            print(
                f"  {filename:<16} {truth:<10} score={score:.4f} "
                f"{'OK ' if hit else 'MISS'} {latency}ms",
                flush=True,
            )

        entry["correct"] = correct
        entry["total"] = len(entry["images"])
        entry["median_latency_ms"] = int(statistics.median(latencies)) if latencies else None
        print(
            f"  -> {correct}/{entry['total']} correct, "
            f"{entry['median_latency_ms']}ms median",
            flush=True,
        )
        report[name] = entry

    out = WEIGHTS / "deepfake_selection.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")

    ranked = sorted(
        (item for item in report.items() if item[1].get("correct") is not None),
        key=lambda pair: (-pair[1]["correct"], pair[1]["median_latency_ms"] or 9999),
    )
    print("\nranking:")
    for name, item in ranked:
        print(
            f"  {item['correct']}/{item['total']}  {item['median_latency_ms']:>5}ms  {name}"
        )
    if ranked:
        print(f"\nchosen: {ranked[0][0]}")
    print(f"written: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
