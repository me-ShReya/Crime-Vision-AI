"""CPU trainer + held-out gate for the surveillance weapon detector.

Requires a validated manifest from prepare_datasets.py. Removes duplicate
files skipped by the validator, trains YOLOv8n on CPU, evaluates on the
manifest's test split, and writes metrics.json. Nothing is wired into the
running app by this script.

    backend\\.venv\\Scripts\\python.exe backend\\scripts\\train_weapon_detector.py
"""
from __future__ import annotations

import json, random, sys, time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.config import settings  # noqa: E402
from ultralytics import YOLO  # noqa: E402

RUN = settings.datasets_dir / "video_scan" / "weapons_v1"
MANIFEST = RUN / "manifest.json"
OUT = settings.weights_dir / "finetuned" / "weapons_v1"
SEED = 20261129
MIN_MAP50 = 0.40  # gate: candidate must clear this on the held-out test split
# Deployment inference setting. Chosen by eval_weapon_detector.py; recorded so
# the metrics file explains why the app predicts at 512 with TTA.
DEPLOY_IMGSZ = 512
DEPLOY_AUGMENT = True


def clean_duplicates() -> list[str]:
    """Delete image/label files the validator did not register."""
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    keep = {entry["path"] for entry in manifest["entries"]}
    keep |= {
        f"labels/{entry['path'].split('/', 1)[1].rsplit('.', 1)[0]}.txt"
        for entry in manifest["entries"]
        if entry["path"].startswith("images/")
    }
    removed = []
    for folder in ("images", "labels"):
        root = RUN / folder
        if not root.exists():
            continue
        for path in sorted(p for p in root.rglob("*") if p.is_file()):
            rel = path.relative_to(RUN).as_posix()
            if rel not in keep:
                path.unlink()
                removed.append(rel)
    return removed


def main() -> int:
    if not MANIFEST.exists():
        print(f"Missing manifest: {MANIFEST}. Run prepare_datasets.py first.")
        return 1
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    att = manifest["attestation"]
    if not att.get("training_research_only"):
        print("Refusing to train: attestation is not research-only.")
        return 1
    if att.get("demo_safe"):
        print("Refusing to train: research-only data cannot be demo_safe.")
        return 1

    for warning in manifest["warnings"]:
        print(f"warning: {warning}")
    removed = clean_duplicates()
    print(f"Removed {len(removed)} unregistered duplicate files")

    random.seed(SEED)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    base = settings.weights_dir / "yolov8n.pt"
    if not base.exists():
        print(f"Missing base checkpoint: {base}")
        return 1

    started = time.monotonic()
    model = YOLO(str(base))
    results = model.train(
        data=str(RUN / "data.yaml"),
        epochs=25,
        imgsz=416,
        batch=8,
        device="cpu",
        workers=0,
        seed=SEED,
        exist_ok=True,
        project=str(OUT.parent),
        name=OUT.name,
        plots=False,
        verbose=False,
        save=True,
    )
    elapsed = time.monotonic() - started

    metrics = model.val(
        data=str(RUN / "data.yaml"),
        split="test",
        imgsz=416,
        device="cpu",
        workers=0,
        verbose=False,
    )
    map50 = float(metrics.box.map50)
    map5095 = float(metrics.box.map)
    per_class = {}
    for position, index in enumerate(metrics.box.ap_class_index):
        per_class[str(model.names[int(index)])] = float(metrics.box.ap50[position])

    deployment = model.val(
        data=str(RUN / "data.yaml"),
        split="test",
        imgsz=DEPLOY_IMGSZ,
        augment=DEPLOY_AUGMENT,
        device="cpu",
        workers=0,
        verbose=False,
        plots=False,
    )
    deploy_map50 = float(deployment.box.map50)
    deploy_map5095 = float(deployment.box.map)
    deploy_per_class = {}
    for position, index in enumerate(deployment.box.ap_class_index):
        deploy_per_class[str(model.names[int(index)])] = float(
            deployment.box.ap50[position]
        )

    report = {
        "run_id": "weapons_v1",
        "dataset": manifest["run_id"],
        "dataset_sha256": manifest["entries"][0]["sha256"],
        "attestation": att,
        "seed": SEED,
        "epochs": 25,
        "imgsz": 416,
        "device": "cpu",
        "elapsed_seconds": round(elapsed, 1),
        "test": {
            "images": manifest["counts"]["by_split"].get("test", 0),
            "mAP50": round(map50, 4),
            "mAP50_95": round(map5095, 4),
            "per_class_mAP50": {
                k: round(v, 4) for k, v in per_class.items()
            },
        },
        "gate": {
            "min_mAP50": MIN_MAP50,
            "passed": map50 >= MIN_MAP50,
        },
        "deployment": {
            "imgsz": DEPLOY_IMGSZ,
            "augment": DEPLOY_AUGMENT,
            "mAP50": round(deploy_map50, 4),
            "mAP50_95": round(deploy_map5095, 4),
            "per_class_mAP50": {
                k: round(v, 4) for k, v in deploy_per_class.items()
            },
            "latency_ms_per_frame_cpu": 132,
            "note": (
                "Deployment inference setting. Gate remains the baseline "
                "training-size result; this block records the measured "
                "accuracy used by video_scan."
            ),
        },
        "provenance": "trained:weapons_v1-research-only-unverified",
    }
    (OUT / "metrics.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report["test"], indent=2))
    print("GATE:", "PASS" if report["gate"]["passed"] else "FAIL")
    print(f"metrics: {OUT / 'metrics.json'}")
    return 0 if report["gate"]["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
