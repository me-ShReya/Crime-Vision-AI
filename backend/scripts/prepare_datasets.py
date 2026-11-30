"""Validate offline training drops and write a manifest for each run.

Nothing here trains a model. It turns a folder of downloaded files into a
hash-stamped, split, attested manifest that a future trainer can trust. The
attestation is deliberately strict: a training set may contain licensed real
people, but the demo must never, and the source must never be guessed.

    backend\\.venv\\Scripts\\python.exe backend\\scripts\\prepare_datasets.py
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.config import settings  # noqa: E402
from app.pipelines.genetic_screen import MARKERS  # noqa: E402
from app.security import sha256_file  # noqa: E402

DATASETS = settings.datasets_dir
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}
AUDIO_EXT = {".wav", ".mp3", ".m4a"}
FRAME_EXT = {".jpg", ".jpeg", ".png"}
SPLITS = {"train", "val", "test"}
MODULES = (
    "image_verify",
    "face_match",
    "video_scan",
    "audio_scan",
    "genetic_screen",
)


def utcnow() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def read_attestation(run: Path) -> dict:
    path = run / "SOURCE.json"
    if not path.exists():
        raise ValueError(
            f"{run}: SOURCE.json is missing — record source, licence and consent "
            "before a dataset can be used"
        )
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{run}: SOURCE.json is not valid JSON: {exc}") from exc

    for field in ("source", "license", "retrieved_at"):
        if not str(data.get(field, "")).strip():
            raise ValueError(f"{run}: SOURCE.json is missing required field '{field}'")
    if data.get("contains_real_people") and not data.get("consent_verified"):
        if not data.get("training_research_only"):
            raise ValueError(
                f"{run}: real people without consent require "
                "training_research_only=true in SOURCE.json (and demo_safe=false)"
            )
        if data.get("demo_safe"):
            raise ValueError(
                f"{run}: training_research_only data cannot be demo_safe"
            )
    if data.get("demo_safe") and data.get("contains_real_people"):
        raise ValueError(
            f"{run}: demo_safe=true cannot contain real people — keep this run "
            "out of the demo"
        )
    return data


def split_for(digest: str, explicit: str | None = None) -> str:
    """Deterministic 70/15/15 split unless the dataset supplies one."""
    if explicit in SPLITS:
        return explicit
    bucket = int(digest[:2], 16) % 100
    return "train" if bucket < 70 else "val" if bucket < 85 else "test"


def register(
    entries: list[dict],
    *,
    relpath: str,
    digest: str,
    size: int,
    label: str,
    split: str | None,
    warnings: list[str],
    **extra,
) -> dict | None:
    """Add an entry once; refuse hash duplicates across different labels."""
    for existing in entries:
        if existing["sha256"] == digest:
            if existing["label"] != label:
                raise ValueError(
                    f"identical file in two classes: {relpath} and "
                    f"{existing['path']} (label {label} / {existing['label']})"
                )
            warnings.append(f"duplicate skipped: {relpath}")
            return None
    entry = {
        "path": relpath,
        "sha256": digest,
        "bytes": size,
        "label": label,
        "split": split_for(digest, split),
    }
    entry.update(extra)
    entries.append(entry)
    return entry


def image_entries(run: Path, labels: tuple[str, ...], folder_name: str,
                  extensions: set[str], warnings: list[str]) -> list[dict]:
    entries: list[dict] = []
    root = run / folder_name
    if not root.exists():
        raise ValueError(f"{run}: {folder_name}/ is missing")
    for label in labels:
        source = root / label
        if not source.is_dir():
            raise ValueError(f"{run}: {folder_name}/{label}/ is missing")
        for path in sorted(p for p in source.rglob("*") if p.is_file()):
            if path.suffix.lower() not in extensions:
                warnings.append(f"ignored unsupported file: {path.relative_to(run)}")
                continue
            parts = path.relative_to(source).parts
            explicit = parts[0] if len(parts) > 1 and parts[0] in SPLITS else None
            register(
                entries,
                relpath=path.relative_to(run).as_posix(),
                digest=sha256_file(path),
                size=path.stat().st_size,
                label=label,
                split=explicit,
                warnings=warnings,
            )
    return entries


def face_entries(run: Path, warnings: list[str]) -> tuple[list[dict], list[dict]]:
    root = run / "identities"
    if not root.exists():
        raise ValueError(f"{run}: identities/ is missing")
    identities = sorted(p for p in root.iterdir() if p.is_dir())
    if len(identities) < 2:
        raise ValueError(
            f"{run}: at least two identities are required to build 1:1 pairs"
        )

    entries: list[dict] = []
    by_identity: dict[str, list[dict]] = {}
    for identity in identities:
        rows: list[dict] = []
        for path in sorted(p for p in identity.rglob("*") if p.is_file()):
            if path.suffix.lower() not in IMAGE_EXT:
                warnings.append(f"ignored unsupported file: {path.relative_to(run)}")
                continue
            entry = register(
                entries,
                relpath=path.relative_to(run).as_posix(),
                digest=sha256_file(path),
                size=path.stat().st_size,
                label=identity.name,
                split=None,
                warnings=warnings,
            )
            if entry is not None:
                rows.append(entry)
        if len(rows) < 2:
            warnings.append(f"identity {identity.name} has fewer than two images")
        by_identity[identity.name] = rows

    half = 500
    same: list[dict] = []
    for rows in by_identity.values():
        for left, right in zip(rows, rows[1:]):
            same.append({"left": left["path"], "right": right["path"], "kind": "same"})
            if len(same) >= half:
                break
        if len(same) >= half:
            break

    different: list[dict] = []
    names = list(by_identity)
    for index, left_name in enumerate(names):
        for right_name in names[index + 1:]:
            left_rows = by_identity[left_name]
            right_rows = by_identity[right_name]
            for left, right in zip(left_rows, right_rows):
                different.append(
                    {"left": left["path"], "right": right["path"], "kind": "different"}
                )
                if len(different) >= half:
                    break
            if len(different) >= half:
                break
        if len(different) >= half:
            break

    if len(same) < 10 or len(different) < 10:
        warnings.append(
            f"only {len(same)} same and {len(different)} different pairs; "
            "calibration needs more identities"
        )
    # Pairs must never cross splits, or the test score leaks into training.
    split_of = {entry["path"]: entry["split"] for entry in entries}
    pairs = [
        pair
        for pair in same + different
        if split_of[pair["left"]] == split_of[pair["right"]]
    ]
    return entries, pairs


def video_entries(run: Path, warnings: list[str]) -> list[dict]:
    yaml_path = run / "data.yaml"
    if not yaml_path.exists():
        raise ValueError(f"{run}: data.yaml is missing (YOLO class names required)")
    names: list[str] = []
    in_names = False
    for line in yaml_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("names:"):
            in_names = True
            inline = stripped[len("names:"):].strip()
            if inline.startswith("[") and inline.endswith("]"):
                names = [n.strip().strip("\"'") for n in inline[1:-1].split(",") if n.strip()]
                in_names = False
            continue
        if in_names and stripped.startswith("- "):
            names.append(stripped[2:].strip().strip("\"'"))
        elif in_names and stripped and not stripped.startswith("#"):
            in_names = False
    if not names:
        raise ValueError(f"{run}: data.yaml has no class names")

    flagged = {"scissors", "baseball bat"}
    if not flagged.intersection(names):
        warnings.append(
            "no flagged class (scissors / baseball bat) in data.yaml — this set "
            "cannot calibrate OBJECT_OF_INTEREST"
        )

    entries: list[dict] = []
    images = run / "images"
    labels = run / "labels"
    if not images.exists() or not labels.exists():
        raise ValueError(f"{run}: images/ and labels/ are required")
    for split in sorted(SPLITS):
        image_dir = images / split
        if not image_dir.exists():
            continue
        label_dir = labels / split
        for path in sorted(p for p in image_dir.iterdir() if p.is_file()):
            if path.suffix.lower() not in FRAME_EXT:
                warnings.append(f"ignored unsupported frame: {path.relative_to(run)}")
                continue
            label_file = label_dir / f"{path.stem}.txt"
            boxes: list[dict] = []
            if label_file.exists():
                for number, line in enumerate(label_file.read_text(encoding="utf-8").splitlines(), 1):
                    tokens = line.split()
                    if not tokens:
                        continue
                    try:
                        class_id = int(tokens[0])
                        coords = [float(t) for t in tokens[1:5]]
                    except (ValueError, IndexError) as exc:
                        raise ValueError(
                            f"{label_file}:{number}: expected 'class x y w h'"
                        ) from exc
                    if class_id >= len(names):
                        raise ValueError(f"{label_file}:{number}: class id out of range")
                    boxes.append({"class": names[class_id], "xywh": coords})
            register(
                entries,
                relpath=path.relative_to(run).as_posix(),
                digest=sha256_file(path),
                size=path.stat().st_size,
                label=boxes[0]["class"] if boxes else "negative",
                split=split,
                warnings=warnings,
                boxes=boxes,
            )
    return entries


def audio_entries(run: Path, warnings: list[str]) -> list[dict]:
    return image_entries(
        run, ("synthetic", "human"), "clips", AUDIO_EXT, warnings
    )


def dna_entries(run: Path, warnings: list[str]) -> list[dict]:
    path = run / "profiles.csv"
    if not path.exists():
        raise ValueError(f"{run}: profiles.csv is missing")
    entries: list[dict] = []
    seen: set[str] = set()
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = set(reader.fieldnames or [])
        missing = set(MARKERS) - fields
        if missing:
            raise ValueError(
                f"{run}: profiles.csv is missing {len(missing)} markers "
                f"({', '.join(sorted(missing)[:5])})"
            )
        if "profile_id" not in fields or "label" not in fields:
            raise ValueError(f"{run}: profiles.csv needs profile_id and label columns")
        for number, row in enumerate(reader, 2):
            profile_id = (row.get("profile_id") or "").strip()
            if not profile_id or profile_id in seen:
                raise ValueError(f"{run}: profiles.csv line {number}: missing/duplicate profile_id")
            seen.add(profile_id)
            values = [(row.get(marker) or "").strip() for marker in MARKERS]
            for marker, value in zip(MARKERS, values):
                if value.upper() in ("", "NA", "N/A", "NAN", "NULL", "."):
                    continue
                try:
                    count = int(float(value))
                except ValueError as exc:
                    raise ValueError(
                        f"{run}: profiles.csv line {number}: {marker}={value!r}"
                    ) from exc
                if count not in (0, 1, 2):
                    raise ValueError(
                        f"{run}: profiles.csv line {number}: {marker} must be 0/1/2/NA"
                    )
            payload = json.dumps(values, separators=(",", ":"))
            digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
            register(
                entries,
                relpath=f"profiles.csv#{profile_id}",
                digest=digest,
                size=len(payload),
                label=(row.get("label") or "").strip() or "unlabelled",
                split=None,
                warnings=warnings,
            )
    return entries


BUILDERS = {
    "image_verify": lambda run, warnings: (
        image_entries(run, ("synthetic", "real"), "images", IMAGE_EXT, warnings),
        [],
    ),
    "face_match": lambda run, warnings: face_entries(run, warnings),
    "video_scan": lambda run, warnings: (video_entries(run, warnings), []),
    "audio_scan": lambda run, warnings: (
        audio_entries(run, warnings),
        [],
    ),
    "genetic_screen": lambda run, warnings: (dna_entries(run, warnings), []),
}


def prepare(module: str, run: Path) -> dict:
    attestation = read_attestation(run)
    warnings: list[str] = []
    if attestation.get("training_research_only") and not attestation.get("consent_verified"):
        warnings.append(
            "consent unverified: research-only training input; images must "
            "never be used as demo fixtures"
        )
    entries, pairs = BUILDERS[module](run, warnings)
    if not entries:
        raise ValueError(f"{run}: no usable inputs found")
    counts = {
        "entries": len(entries),
        "by_label": dict(Counter(entry["label"] for entry in entries)),
        "by_split": dict(Counter(entry["split"] for entry in entries)),
    }
    if pairs:
        counts["pairs"] = len(pairs)
        counts["pairs_by_kind"] = dict(Counter(pair["kind"] for pair in pairs))
    manifest = {
        "module": module,
        "run_id": run.name,
        "generated_at": utcnow(),
        "attestation": attestation,
        "counts": counts,
        "entries": entries,
        "warnings": warnings,
    }
    if pairs:
        manifest["pairs"] = pairs
    target = run / "manifest.json"
    target.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare offline training datasets")
    parser.add_argument("--module", choices=MODULES, help="only prepare one module")
    args = parser.parse_args()

    if not DATASETS.exists():
        print(f"No {DATASETS} directory yet — see backend/datasets/README.md")
        return 0

    built = 0
    for module in MODULES:
        if args.module and module != args.module:
            continue
        parent = DATASETS / module
        if not parent.exists():
            continue
        for run in sorted(p for p in parent.iterdir() if p.is_dir()):
            print(f"[{module}] {run.name}")
            try:
                manifest = prepare(module, run)
            except ValueError as exc:
                print(f"  FAILED: {exc}")
                return 1
            counts = manifest["counts"]
            print(
                f"  {counts['entries']} inputs | splits={counts['by_split']} "
                f"| labels={counts['by_label']}"
            )
            for warning in manifest["warnings"][:5]:
                print(f"  warning: {warning}")
            built += 1

    if not built:
        print("No dataset runs found. Drop files into backend/datasets/ first.")
    else:
        print(f"\nPrepared {built} run(s). Manifests are ready for training.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
