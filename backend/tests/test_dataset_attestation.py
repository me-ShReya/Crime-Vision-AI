"""Attestation rules for offline training drops."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
SCRIPT = BACKEND / "scripts" / "prepare_datasets.py"


def _module():
    spec = importlib.util.spec_from_file_location("prepare_datasets", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _write(tmp_path: Path, **overrides) -> Path:
    payload = {
        "source": "Kaggle: test",
        "license": "CC BY 4.0",
        "url": "https://example.test",
        "retrieved_at": "2026-11-29",
        "contains_real_people": True,
        "consent_verified": False,
        "demo_safe": False,
    }
    payload.update(overrides)
    run = tmp_path / "run"
    run.mkdir()
    (run / "SOURCE.json").write_text(json.dumps(payload), encoding="utf-8")
    return run


def test_unverified_real_people_rejected_by_default(tmp_path) -> None:
    module = _module()
    with pytest.raises(ValueError, match="training_research_only"):
        module.read_attestation(_write(tmp_path))


def test_research_only_allows_unverified_consent(tmp_path) -> None:
    module = _module()
    run = _write(tmp_path, training_research_only=True)
    attestation = module.read_attestation(run)
    assert attestation["training_research_only"] is True
    assert attestation["consent_verified"] is False


def test_research_only_cannot_be_demo_safe(tmp_path) -> None:
    module = _module()
    run = _write(tmp_path, training_research_only=True, demo_safe=True)
    with pytest.raises(ValueError, match="demo_safe"):
        module.read_attestation(run)


def test_missing_source_rejected(tmp_path) -> None:
    module = _module()
    run = tmp_path / "run"
    run.mkdir()
    with pytest.raises(ValueError, match="SOURCE.json is missing"):
        module.read_attestation(run)
