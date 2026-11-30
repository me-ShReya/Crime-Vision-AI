"""1:1 demo identity verification — no gallery, no profile without verification."""

from __future__ import annotations

import importlib
from pathlib import Path

import numpy as np

identity = importlib.import_module("app.pipelines.identity_match")
PipelineContext = importlib.import_module("app.pipelines.context").PipelineContext


def _ctx(tmp_path: Path, modality: str) -> PipelineContext:
    return PipelineContext(
        evidence_id=1,
        case_id=1,
        module="identity_match",
        path=tmp_path / "upload.bin",
        filename="upload.bin",
        mime="application/octet-stream",
        modality=modality,
        artifact_dir=tmp_path / "artifacts",
    )


def test_status_bands() -> None:
    assert identity._status(0.80, 0.50, 0.35) == "MATCH"
    assert identity._status(0.40, 0.50, 0.35) == "INCONCLUSIVE"
    assert identity._status(0.10, 0.50, 0.35) == "NO_MATCH"
    assert identity._status(None, 0.50, 0.35) == "NOT_APPLICABLE"


def test_repeated_face_in_video_is_not_ambiguous(tmp_path, monkeypatch) -> None:
    """The same subject in many frames is corroboration, not ambiguity."""
    import numpy as np

    monkeypatch.setattr(
        identity, "detect_faces", lambda frame, max_faces: [object()]
    )
    monkeypatch.setattr(identity, "embedding", lambda face: np.ones(4, dtype=np.float32))
    video_scan = importlib.import_module("app.pipelines.video_scan")
    monkeypatch.setattr(
        video_scan, "_sample", lambda *a, **k: [(0.0, object()), (1.0, object())]
    )
    reference = np.ones(4, dtype=np.float32)
    score, faces, warning = identity._face_score(_ctx(tmp_path, "VIDEO"), reference)
    assert score == 4.0
    assert faces == 1
    assert warning is None


def test_no_enrollment_releases_nothing(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(identity.settings, "identity_dir", tmp_path / "missing")
    monkeypatch.setattr(identity, "_enrollment", None)
    result = identity.run(_ctx(tmp_path, "IMAGE"))
    assert result.label == identity.INCONCLUSIVE
    assert result.outputs["profile_released"] is False
    assert "enrollment" in " ".join(result.warnings).lower()


def test_profile_only_released_when_all_channels_match(tmp_path, monkeypatch) -> None:
    enrolled = {
        "subject_id": "demo-self-enrolled-01",
        "display_name": "Demo Subject",
        "details": {"role": "participant"},
        "disclaimer": "NOT AN OFFICIAL RECORD",
    }
    monkeypatch.setattr(
        identity,
        "_load_enrollment",
        lambda: (enrolled, np.zeros(512, dtype=np.float32), np.zeros(192, dtype=np.float32)),
    )
    monkeypatch.setattr(identity, "_face_score", lambda ctx, ref: (0.91, 1, None))
    monkeypatch.setattr(identity, "_voice_score", lambda ctx, ref: (0.82, None))

    passed = identity.run(_ctx(tmp_path, "AUDIO"))
    assert passed.label == identity.VERIFIED
    assert passed.outputs["profile_released"] is True
    assert passed.outputs["profile"]["display_name"] == "Demo Subject"

    monkeypatch.setattr(identity, "_voice_score", lambda ctx, ref: (0.20, None))
    failed = identity.run(_ctx(tmp_path, "AUDIO"))
    assert failed.label == identity.NOT_VERIFIED
    assert failed.outputs["profile_released"] is False
    assert failed.outputs["profile"] is None


def test_inconclusive_channel_withholds_profile(tmp_path, monkeypatch) -> None:
    enrolled = {
        "subject_id": "demo-self-enrolled-01",
        "display_name": "Demo Subject",
        "details": {},
        "disclaimer": "NOT AN OFFICIAL RECORD",
    }
    monkeypatch.setattr(
        identity,
        "_load_enrollment",
        lambda: (enrolled, np.zeros(512, dtype=np.float32), np.zeros(192, dtype=np.float32)),
    )
    monkeypatch.setattr(identity, "_face_score", lambda ctx, ref: (0.92, 1, None))
    monkeypatch.setattr(identity, "_voice_score", lambda ctx, ref: (0.40, None))

    result = identity.run(_ctx(tmp_path, "VIDEO"))
    assert result.label == identity.INCONCLUSIVE
    assert result.outputs["profile_released"] is False
