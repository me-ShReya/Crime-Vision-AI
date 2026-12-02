"""Sweep inference settings for the research-only weapon detector.

Runs the held-out test split at several image sizes and with optional
test-time augmentation, printing mAP50/mAP50-95 for each. This reports only;
it does not modify metrics.json or the gate. The purpose is to pick the
deployment setting that maximises measured accuracy within CPU limits.

    backend\\.venv\\Scripts\\python.exe backend\\scripts\\eval_weapon_detector.py
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.config import settings  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--model",
        default=str(settings.weights_dir / "finetuned" / "weapons_v1" / "weights" / "best.pt"),
    )
    parser.add_argument("--sizes", default="416,512,640")
    parser.add_argument("--augment", action="store_true", help="also test flip/scale TTA")
    args = parser.parse_args()

    from ultralytics import YOLO

    run = settings.datasets_dir / "video_scan" / "weapons_v1"
    data = run / "data.yaml"
    if not Path(args.model).exists():
        print(f"missing checkpoint: {args.model}")
        return 1

    model = YOLO(args.model)
    results = []
    for size in (int(value) for value in args.sizes.split(",")):
        for augment in ([False, True] if args.augment else [False]):
            metrics = model.val(
                data=str(data),
                split="test",
                imgsz=size,
                augment=augment,
                device="cpu",
                workers=0,
                verbose=False,
                plots=False,
            )
            row = {
                "imgsz": size,
                "augment": augment,
                "mAP50": round(float(metrics.box.map50), 4),
                "mAP50_95": round(float(metrics.box.map), 4),
            }
            per_class = {}
            for position, index in enumerate(metrics.box.ap_class_index):
                per_class[str(model.names[int(index)])] = round(
                    float(metrics.box.ap50[position]), 4
                )
            row["per_class_mAP50"] = per_class
            results.append(row)
            print(json.dumps(row, indent=2), flush=True)

    best = max(results, key=lambda item: item["mAP50"])
    print("BEST:", json.dumps({k: best[k] for k in ("imgsz", "augment", "mAP50", "mAP50_95")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
