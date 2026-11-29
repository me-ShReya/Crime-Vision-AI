"""Inspect unlabeled dataset ZIPs without extracting them.

The files may have random names, so this reads only ZIP metadata and small
samples of CSV/YAML text, then proposes which module each dataset belongs to.
It never writes dataset files and refuses ZIPs with path-traversal entries.

    backend\\.venv\\Scripts\\python.exe backend\\scripts\\inspect_dataset_zips.py
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.config import settings  # noqa: E402

INCOMING = settings.datasets_dir / "incoming"

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}
AUDIO_EXT = {".wav", ".mp3", ".m4a", ".flac"}
FRAME_EXT = {".jpg", ".jpeg", ".png"}
FAKE_HINTS = {"synthetic", "fake", "ai", "generated", "gan", "deepfake"}
REAL_HINTS = {"real", "genuine", "human", "authentic"}


def normalise(name: str) -> str:
    """Convert a ZIP entry to a safe relative POSIX path."""
    path = name.replace("\\", "/")
    parts = path.split("/")
    if path.startswith("/") or re.match(r"^[A-Za-z]:", path):
        raise ValueError(f"absolute path in ZIP: {name}")
    if ".." in parts:
        raise ValueError(f"path traversal in ZIP: {name}")
    return "/".join(part for part in parts if part not in ("", "."))


def strip_wrapper(names: list[str]) -> list[str]:
    """Remove a single common top folder (e.g. 'dataset/') if one wraps all."""
    if not names:
        return names
    first = {name.split("/")[0] for name in names}
    if len(first) == 1:
        wrapper = next(iter(first))
        if "/" in names[0] and wrapper.lower() not in {
            "images", "labels", "clips", "identities", "train", "val", "test"
        }:
            return [name.split("/", 1)[1] if "/" in name else name for name in names]
    return names


def read_head(zf: zipfile.ZipFile, name: str, limit: int = 8192) -> str:
    with zf.open(name) as handle:
        return handle.read(limit).decode("utf-8-sig", errors="replace")


def propose(zf: zipfile.ZipFile) -> dict:
    raw_names = [entry for entry in zf.namelist() if not entry.endswith("/")]
    for entry in raw_names:
        normalise(entry)
    names = strip_wrapper([normalise(entry) for entry in raw_names])

    suffixes = Counter(Path(name).suffix.lower() for name in names)
    images = [name for name in names if Path(name).suffix.lower() in IMAGE_EXT]
    audio = [name for name in names if Path(name).suffix.lower() in AUDIO_EXT]
    csvs = [name for name in names if name.lower().endswith(".csv")]
    yamls = [
        name for name in names
        if Path(name).name.lower() in ("data.yaml", "data.yml", "dataset.yaml")
    ]
    yolo_labels = [
        name for name in names
        if name.lower().endswith(".txt") and "label" in name.lower()
    ]

    evidence: list[str] = []
    module = "UNKNOWN"
    confidence = "low"

    for csv_name in csvs[:6]:
        head = read_head(zf, csv_name)
        rs_count = len(set(re.findall(r"\brs\d{3,10}\b", head.splitlines()[0] if head else "")))
        if rs_count >= 20:
            module = "genetic_screen"
            confidence = "high"
            evidence.append(f"{csv_name}: header has {rs_count} rsID columns")
            break

    if module == "UNKNOWN" and yamls and yolo_labels:
        module = "video_scan"
        confidence = "high"
        evidence.append(
            f"{len(yolo_labels)} YOLO label files + {yamls[0]}"
        )

    if module == "UNKNOWN" and audio and len(audio) > len(images):
        module = "audio_scan"
        confidence = "high" if len(audio) >= 50 else "medium"
        evidence.append(f"{len(audio)} audio files vs {len(images)} images")
        folders = {
            part.lower()
            for name in audio
            for part in Path(name).parts[:-1]
        }
        if folders & FAKE_HINTS and folders & REAL_HINTS:
            evidence.append("synthetic/ and real-style folders present")

    if module == "UNKNOWN" and images:
        folders = Counter(
            "/".join(Path(name).parts[:-1]) for name in images
        )
        leaf_parts = {
            part.lower()
            for name in images
            for part in Path(name).parts[:-1]
        }
        has_fake = bool(leaf_parts & FAKE_HINTS)
        has_real = bool(leaf_parts & REAL_HINTS)
        identity_dirs = [
            folder for folder, count in folders.items() if count >= 2
        ]
        if has_fake and has_real:
            module = "image_verify"
            confidence = "high"
            evidence.append(
                f"synthetic/real folders over {len(images)} images"
            )
        elif len(identity_dirs) >= 2 and len(identity_dirs) * 2 >= len(folders):
            module = "face_match"
            confidence = "high" if len(identity_dirs) >= 10 else "medium"
            evidence.append(
                f"{len(identity_dirs)} identity-like folders with >=2 images"
            )
        else:
            module = "image_verify"
            confidence = "low"
            evidence.append(
                f"{len(images)} images with no clear synthetic/real or identity layout"
            )

    if module == "UNKNOWN":
        evidence.append(
            "no recognisable layout; need source URL or a sample file listing"
        )

    return {
        "proposed_module": module,
        "confidence": confidence,
        "files": len(names),
        "extensions": dict(suffixes.most_common(8)),
        "sample_paths": names[:6],
        "evidence": evidence,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect unlabeled dataset ZIPs")
    parser.add_argument("directory", nargs="?", default=str(INCOMING))
    args = parser.parse_args()
    root = Path(args.directory)

    if not root.exists():
        print(f"No incoming directory at {root}")
        print(f"Copy the ZIPs into {INCOMING} and run this again.")
        return 0

    zips = sorted(
        p for p in root.iterdir()
        if p.is_file() and p.suffix.lower() in (".zip", ".7z", ".rar")
    )
    if not zips:
        print(f"No ZIP files found in {root}")
        return 0

    report = []
    for path in zips:
        print(f"\n=== {path.name} ===")
        if path.suffix.lower() != ".zip":
            result = {
                "proposed_module": "UNKNOWN",
                "confidence": "low",
                "error": f"only .zip can be inspected safely; convert {path.name} first",
            }
        else:
            try:
                with zipfile.ZipFile(path) as archive:
                    result = propose(archive)
            except (zipfile.BadZipFile, ValueError) as exc:
                result = {
                    "proposed_module": "UNKNOWN",
                    "confidence": "low",
                    "error": f"{type(exc).__name__}: {exc}",
                }
        result["zip"] = path.name
        report.append(result)
        print(f"  proposed: {result['proposed_module']} ({result['confidence']})")
        for item in result.get("evidence", []):
            print(f"  - {item}")
        if "error" in result:
            print(f"  ERROR: {result['error']}")

    destination = root / "inspection.json"
    destination.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"\nWrote {destination}")
    print("Confirm or correct each proposed_module before training.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
