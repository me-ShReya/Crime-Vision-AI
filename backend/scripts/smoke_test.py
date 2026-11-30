"""Day 0 smoke test: run every real pipeline, then build a real PDF.

This is the gate the blueprint calls non-negotiable. It does not stub a model,
replay a JSON fixture, or assert a hard-coded score. It loads the same
checkpoints the API loads, runs them over ``backend/fixtures``, and checks the
part that matters: each module returns a well-formed envelope with a label,
limitations, provenance and at least one measurable runtime.

    backend\\.venv\\Scripts\\python.exe backend\\scripts\\smoke_test.py

Writes nothing into the project; all derived artifacts go to a temp directory.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.pipelines import registry  # noqa: E402
from app.pipelines.base import ModuleResult  # noqa: E402
from app.pipelines.context import PipelineContext  # noqa: E402
from app.pipelines.report_pdf import build_report  # noqa: E402
from app.security import sha256_file  # noqa: E402

MEDIA = BACKEND / "fixtures" / "media"
DNA = BACKEND / "fixtures" / "dna"

# (module, fixture, pair fixture, mime, modality)
CASES = [
    ("image_verify", MEDIA / "gan_face.jpg", None, "image/jpeg", "IMAGE"),
    (
        "face_match",
        MEDIA / "gan_face.jpg",
        MEDIA / "gan_face_variant.jpg",
        "image/jpeg",
        "IMAGE",
    ),
    ("video_scan", MEDIA / "lobby.mp4", None, "video/mp4", "VIDEO"),
    ("audio_scan", MEDIA / "interview.wav", None, "audio/x-wav", "AUDIO"),
    ("genetic_screen", DNA / "profile_light.csv", None, "text/csv", "DNA"),
    # Identity runs against the optional enrollment. With no enrollment it
    # returns IDENTITY_INCONCLUSIVE; with one, fixtures are unrelated people,
    # so the expected label is IDENTITY_NOT_VERIFIED. Either is a valid run.
    ("identity_match", MEDIA / "gan_face.jpg", None, "image/jpeg", "IMAGE"),
    ("identity_match", MEDIA / "interview.wav", None, "audio/x-wav", "AUDIO"),
]


def run_one(name: str, source: Path, pair: Path | None, mime: str, modality: str,
            root: Path, index: int) -> tuple[ModuleResult, dict]:
    if not source.exists():
        raise FileNotFoundError(
            f"{source} is missing — run backend/scripts/make_fixtures.py first"
        )
    artifacts = root / "artifacts" / name
    artifacts.mkdir(parents=True, exist_ok=True)

    ctx = PipelineContext(
        evidence_id=index + 1,
        case_id=1,
        module=name,
        path=source,
        filename=source.name,
        mime=mime,
        modality=modality,
        artifact_dir=artifacts,
        pair_path=pair,
        pair_filename=pair.name if pair else None,
    )
    pipeline = registry.get_pipeline(name)
    started = time.perf_counter()
    result: ModuleResult = pipeline(ctx)
    wall_ms = int((time.perf_counter() - started) * 1000)

    envelope = result.envelope()
    assert result.label, f"{name}: no label"
    assert result.provenance, f"{name}: no provenance"
    assert result.limitations, f"{name}: no limitations"
    assert wall_ms > 0 and result.latency_ms > 0, f"{name}: no latency recorded"
    assert envelope["runtime"]["device"] == "cpu", f"{name}: not CPU"
    assert "outputs" in envelope and "label" in envelope["outputs"]
    for artifact in result.artifacts:
        filename = artifact["name"] if isinstance(artifact, dict) else artifact
        assert (artifacts / filename).exists(), f"{name}: missing artifact {filename}"

    return result, {
        "id": index + 1,
        "evidence_id": index + 1,
        "module_name": name,
        "prediction_label": result.label,
        "confidence": result.confidence,
        "review_status": "PENDING",
        "metrics": envelope,
        "artifacts": result.artifacts,
    }


def main() -> int:
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="crimevision-smoke-") as scratch:
        root = Path(scratch)
        results: list[dict] = []
        evidence: list[dict] = []

        print("Crime Vision AI — module smoke test (CPU, real inference)")
        print("=" * 62)
        for index, (name, source, pair, mime, modality) in enumerate(CASES):
            print(f"[{index + 1}/{len(CASES)}] {name:<16} {source.name}", flush=True)
            result, row = run_one(name, source, pair, mime, modality, root, index)
            results.append(row)
            evidence.append(
                {
                    "id": index + 1,
                    "original_filename": source.name,
                    "modality": modality,
                    "file_size": source.stat().st_size,
                    "sha256_hash": sha256_file(source),
                }
            )
            print(
                f"    -> {result.label} | {result.latency_ms} ms | "
                f"artifacts={len(result.artifacts)}",
                flush=True,
            )

        print(f"[{len(CASES) + 1}/{len(CASES) + 1}] report_pdf", flush=True)
        pdf = root / "smoke-dossier.pdf"
        summary = build_report(
            case={
                "case_number": "CR-SMOKE",
                "title": "Smoke test",
                "summary": "Generated from live pipeline output; no real case.",
                "status": "OPEN",
                "lead_officer_name": "Automated smoke test",
            },
            evidence=evidence,
            results=results,
            audit=[],
            output_path=pdf,
            vault=root,
            generated_by="smoke_test.py",
        )
        data = pdf.read_bytes()
        assert data.startswith(b"%PDF"), "report is not a PDF"
        assert len(data) > 5000, f"report is suspiciously small: {len(data)} bytes"
        print(f"    -> {len(data)} bytes | sha256={summary.get('sha256', 'n/a')}")

    seconds = time.perf_counter() - started
    print("=" * 62)
    print(f"PASS — {len(CASES)} module runs + PDF in {seconds:.1f}s")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001 - a smoke test should say why
        print(f"FAIL — {type(exc).__name__}: {exc}", file=sys.stderr)
        raise
