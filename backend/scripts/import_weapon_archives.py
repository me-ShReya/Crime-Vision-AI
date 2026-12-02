"""One-off importer: supplied weapon archives -> validated YOLO dataset.

The two source archives are **not** redistributed with this project. They are
placed in ``backend/datasets/incoming/`` (git-ignored) and this script converts
them into the layout expected by ``prepare_datasets.py``:

* ``archive (2).zip``: weapon images with corrupted class IDs. Class IDs are
  rebuilt from the filename prefix (e.g. ``Handgun_12.jpg``).
* ``archive (3).zip``: knife images annotated by a VLM in 0-1000 coordinates.
  The text boxes are converted to YOLO normalised coordinates and class
  ``Knife``.

The source licence, URL and consent are unknown, so the generated
``SOURCE.json`` is explicitly ``training_research_only`` and ``demo_safe:
false``. These images must never become demo fixtures.

    backend\\.venv\\Scripts\\python.exe backend\\scripts\\import_weapon_archives.py
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
DATASET = BACKEND / "datasets" / "video_scan" / "weapons_v1"
DEFAULT_SOURCE = BACKEND / "datasets" / "incoming"

CLASSES = [
    "Automatic Rifle",
    "Bazooka",
    "Grenade Launcher",
    "Handgun",
    "Knife",
    "Shotgun",
    "SMG",
    "Sniper",
    "Sword",
]
PREFIX_TO_ID = {name: index for index, name in enumerate(CLASSES)}


def safe(name: str) -> str | None:
    """Reject absolute paths and ``..`` traversal in archive members."""
    path = name.replace("\\", "/")
    if path.startswith("/") or (len(path) > 1 and path[1] == ":"):
        return None
    parts = path.split("/")
    if ".." in parts:
        return None
    return "/".join(part for part in parts if part not in ("", "."))


def split_for(data: bytes) -> str:
    """Deterministic 70/15/15 split keyed by image bytes, not filename."""
    bucket = int(hashlib.sha256(data).hexdigest()[:2], 16) % 100
    return "train" if bucket < 70 else "val" if bucket < 85 else "test"


def prefix_of(stem: str) -> str | None:
    """Return the class name encoded in an archive (2) filename, if present."""
    cleaned = re.sub(r"_\d+(?: \(\d+\))?$", "", stem)
    return cleaned if cleaned in PREFIX_TO_ID else None


def write_pair(split: str, stem: str, image: bytes, boxes: list[str]) -> None:
    (DATASET / "images" / split).mkdir(parents=True, exist_ok=True)
    (DATASET / "labels" / split).mkdir(parents=True, exist_ok=True)
    ext = ".png" if image[:8] == b"\x89PNG\r\n\x1a\n" else ".jpg"
    (DATASET / "images" / split / f"{stem}{ext}").write_bytes(image)
    (DATASET / "labels" / split / f"{stem}.txt").write_text(
        "".join(boxes), encoding="utf-8"
    )


def repair_archive2(source_dir: Path) -> dict[str, int]:
    stats = {"images": 0, "boxes": 0, "skipped": 0}
    with zipfile.ZipFile(source_dir / "archive (2).zip") as archive:
        labels: dict[str, list[str]] = {}
        for raw in archive.namelist():
            name = safe(raw)
            if not name or "/labels/" not in name or not name.endswith(".txt"):
                continue
            if "/test/" in name:
                continue
            ids = []
            for line in archive.read(name).decode("utf-8", errors="replace").splitlines():
                parts = line.split()
                if len(parts) >= 5:
                    ids.append(parts[1:5])
            labels[Path(name).stem] = ids

        for raw in archive.namelist():
            name = safe(raw)
            if not name or "/images/" not in name or "/test/" in name:
                continue
            if Path(name).suffix.lower() not in (".jpg", ".jpeg", ".png"):
                continue
            stem = Path(name).stem
            class_name = prefix_of(stem)
            if class_name is None or stem not in labels:
                stats["skipped"] += 1
                continue
            image = archive.read(name)
            class_id = PREFIX_TO_ID[class_name]
            boxes = []
            for coords in labels[stem]:
                try:
                    values = [float(value) for value in coords]
                except ValueError:
                    continue
                if not all(0 <= value <= 1 for value in values[:2]) or not (
                    0 < values[2] <= 1 and 0 < values[3] <= 1
                ):
                    continue
                boxes.append(
                    f"{class_id} " + " ".join(f"{value:.6f}" for value in values) + "\n"
                )
            write_pair(split_for(image), "w_" + stem, image, boxes)
            stats["images"] += 1
            stats["boxes"] += len(boxes)
    return stats


def convert_knife_vlm(source_dir: Path) -> dict[str, int]:
    stats = {"images": 0, "boxes": 0, "skipped": 0}
    with zipfile.ZipFile(source_dir / "archive (3).zip") as archive:
        members = set(archive.namelist())
        data = json.loads(archive.read("Grounding_VLM_Dataset/dataset.json"))
        folder = "Grounding_VLM_Dataset/images/"
        for item in data:
            name = item.get("image", "")
            raw = folder + name
            if safe(raw) != raw or raw not in members:
                stats["skipped"] += 1
                continue
            box = None
            for turn in item.get("conversations", []):
                if turn.get("from") != "vlm":
                    continue
                match = re.search(
                    r"detected at\s*\[\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\]",
                    turn.get("value", ""),
                    re.I,
                )
                if match:
                    box = [int(value) for value in match.groups()]
                    break
            if box is None:
                stats["skipped"] += 1
                continue
            x1, y1, x2, y2 = [min(1000, max(0, value)) / 1000 for value in box]
            xc, yc = (x1 + x2) / 2, (y1 + y2) / 2
            width, height = x2 - x1, y2 - y1
            if width <= 0 or height <= 0:
                stats["skipped"] += 1
                continue
            image = archive.read(raw)
            stem = "kv_" + Path(name).stem
            line = f"{PREFIX_TO_ID['Knife']} {xc:.6f} {yc:.6f} {width:.6f} {height:.6f}\n"
            write_pair(split_for(image), stem, image, [line])
            stats["images"] += 1
            stats["boxes"] += 1
    return stats


def main() -> int:
    if DATASET.exists():
        print(f"Refusing to overwrite existing dataset: {DATASET}")
        return 1
    DATASET.mkdir(parents=True)

    source = {
        "source": "UNVERIFIED: user-supplied archives (archive (2).zip, archive (3).zip)",
        "license": "UNVERIFIED - Kaggle slug and licence not supplied",
        "url": "unknown",
        "retrieved_at": "2026-11-29",
        "contains_real_people": True,
        "consent_verified": False,
        "training_research_only": True,
        "demo_safe": False,
        "notes": (
            "Research-only training input. ~8% of sampled images contain faces "
            "(5/60 SCRFD detections). Never use these images as demo fixtures. "
            "Class IDs in archive (2) were repaired from filename prefixes; "
            "archive (3) text boxes were converted to YOLO format."
        ),
    }
    (DATASET / "SOURCE.json").write_text(
        json.dumps(source, indent=2) + "\n", encoding="utf-8"
    )
    (DATASET / "data.yaml").write_text(
        "path: .\ntrain: images/train\nval: images/val\ntest: images/test\n"
        "nc: 9\nnames:\n" + "".join(f"  - '{name}'\n" for name in CLASSES),
        encoding="utf-8",
    )

    archive2 = repair_archive2(DEFAULT_SOURCE)
    archive3 = convert_knife_vlm(DEFAULT_SOURCE)
    print("archive (2) repair:", archive2)
    print("archive (3) knife VLM:", archive3)
    print("dataset:", DATASET)
    print(
        "next: backend\\.venv\\Scripts\\python.exe backend\\scripts\\prepare_datasets.py"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
