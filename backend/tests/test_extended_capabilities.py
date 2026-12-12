"""Tests for the extended offline capabilities.

Heavyweight models are deliberately monkeypatched here: accuracy and latency
are measured by ``scripts/validate_models.py`` and the smoke test, not by unit tests.
These tests protect the API surface, custody rules, and correlation logic.
"""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path

from conftest import IMAGE_FIXTURE

from app import storage, worker
from app.pipelines.context import PipelineContext
from app.pipelines.registry import available
from app.routers import analyze, evidence, intelligence
from app.schemas import CCTVFrameOut


def create_case(client, headers) -> dict:
    response = client.post(
        "/api/cases",
        json={"title": "Extended capability case", "summary": "Synthetic test case"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_registry_exposes_all_requested_modules() -> None:
    modules = set(available())
    for name in (
        "scene_describe",
        "scene_3d",
        "text_scan",
        "forensic_timeline",
        "evidence_fusion",
    ):
        assert name in modules
    for name in modules:
        assert name in analyze.MODULE_MODALITIES


def test_text_plain_is_sniffed_and_mapped_to_doc() -> None:
    assert storage.resolve_mime(b"pasted note\n", "text/plain") == "text/plain"
    assert storage.resolve_mime(b"\x00\x01binary", "text/plain") is None
    assert storage.modality_for("text/plain") == "DOC"


def test_pasted_text_creates_immutable_doc_evidence(client, examiner) -> None:
    case = create_case(client, examiner)
    response = client.post(
        f"/api/cases/{case['id']}/text",
        json={
            "title": "Witness note",
            "text": "At 21:14 the gate camera recorded movement.",
            "captured_at": "2026-11-30T21:14:00Z",
        },
        headers=examiner,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["modality"] == "DOC"
    assert body["mime_type"] == "text/plain"
    assert body["sha256_hash"] == hashlib.sha256(
        b"At 21:14 the gate camera recorded movement."
    ).hexdigest()
    assert body["captured_at"] == "2026-11-30T21:14:00Z"

    queued = client.post(
        "/api/analyze",
        json={"evidence_id": body["id"], "modules": ["text_scan"]},
        headers=examiner,
    )
    assert queued.status_code == 202, queued.text


def test_audio_params_reach_the_job(client, examiner, monkeypatch) -> None:
    from app.db import SessionLocal
    from app.models import AnalysisJob

    case = create_case(client, examiner)
    with IMAGE_FIXTURE.open("rb") as handle:
        image = client.post(
            f"/api/cases/{case['id']}/evidence",
            files={"file": ("note.jpg", handle, "image/jpeg")},
            headers=examiner,
        ).json()
    # Audio modality is validated by the router; create a DB row directly so
    # this test stays focused on parameter plumbing.
    from app.models import Evidence, utcnow

    with SessionLocal() as db:
        item = Evidence(
            case_id=case["id"],
            modality="AUDIO",
            original_filename="clip.wav",
            stored_path="originals/clip.wav",
            mime_type="audio/wav",
            file_size=1,
            sha256_hash="a" * 64,
            uploaded_at=utcnow(),
        )
        db.add(item)
        db.flush()
        evidence_id = item.id
        db.commit()

    response = client.post(
        "/api/analyze",
        json={
            "evidence_id": evidence_id,
            "modules": ["audio_scan"],
            "params": {"language": "hi", "translate": True},
        },
        headers=examiner,
    )
    assert response.status_code == 202, response.text
    with SessionLocal() as db:
        job = db.get(AnalysisJob, response.json()["job_ids"][0])
        assert json.loads(job.params_json)["language"] == "hi"
        assert json.loads(job.params_json)["translate"] is True


def test_case_chat_is_grounded_and_labelled(client, examiner, monkeypatch) -> None:
    def fake_chat(question, context, history=None):
        assert "video_scan" in context
        return "The indexed result records a person detection; review the original."

    monkeypatch.setattr(intelligence, "chat_complete", fake_chat)
    events = [
        {
            "evidence_id": 1,
            "filename": "clip.mp4",
            "sha256": "b" * 64,
            "captured_at": None,
            "created_at": "2026-11-30T00:00:00Z",
            "module": "video_scan",
            "label": "OBJECTS_DETECTED",
            "offset_s": 2.0,
            "summary": "person detected",
            "is_current": False,
        }
    ]
    monkeypatch.setattr(intelligence.worker, "_case_events", lambda *args, **kwargs: events)
    case = create_case(client, examiner)
    response = client.post(
        f"/api/cases/{case['id']}/chat",
        json={"question": "What was observed?"},
        headers=examiner,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert "person detection" in body["answer"]
    assert "Decision support only" in body["disclaimer"]
    assert body["sources"][0]["evidence_id"] == 1


def test_case_chat_reports_local_model_failure_as_503(
    client, examiner, monkeypatch
) -> None:
    def broken_chat(question, context, history=None):
        raise RuntimeError("torchaudio runtime is broken")

    monkeypatch.setattr(intelligence, "chat_complete", broken_chat)
    case = create_case(client, examiner)
    response = client.post(
        f"/api/cases/{case['id']}/chat",
        json={"question": "What was observed?"},
        headers=examiner,
    )
    assert response.status_code == 503, response.text
    assert "local chat model" in response.json()["detail"].lower()


def test_case_timeline_orders_events(client, examiner, monkeypatch) -> None:
    events = [
        {
            "evidence_id": 2,
            "filename": "note.txt",
            "sha256": "c" * 64,
            "captured_at": "2026-11-30T21:14:00Z",
            "created_at": "2026-11-30T00:00:00Z",
            "module": "text_scan",
            "label": "TEXT_SUMMARISED",
            "offset_s": None,
            "summary": "note",
            "is_current": False,
        },
        {
            "evidence_id": 1,
            "filename": "clip.mp4",
            "sha256": "d" * 64,
            "captured_at": "2026-11-30T21:13:58Z",
            "created_at": "2026-11-30T00:00:00Z",
            "module": "video_scan",
            "label": "OBJECTS_DETECTED",
            "offset_s": 1.0,
            "summary": "person",
            "is_current": False,
        },
    ]
    monkeypatch.setattr(intelligence.worker, "_case_events", lambda *args, **kwargs: events)
    case = create_case(client, examiner)
    response = client.get(f"/api/cases/{case['id']}/timeline", headers=examiner)
    assert response.status_code == 200, response.text
    body = response.json()
    assert [item["evidence_id"] for item in body["events"]] == [1, 2]


def test_deployment_status_is_honest_about_cpu_scaling(client, examiner) -> None:
    response = client.get("/api/system/deployment", headers=examiner)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["configured_workers"] >= 1
    assert body["active_workers"] >= 0
    assert body["queue_capacity"] > 0
    assert "CPU-only" in body["disclaimer"]
    assert body["mode"] in {"local", "distributed"}
    assert body["broker"] in {"in-process", "redis-streams"}
    assert body["database"] in {"sqlite", "postgresql"}


def test_cctv_frame_endpoint_accepts_base64_jpeg(client, examiner, monkeypatch) -> None:
    def fake_analyse(case_id, frame_data, camera, timestamp, db, user):
        return CCTVFrameOut(
            case_id=case_id,
            camera=camera,
            frame_sha256=hashlib.sha256(frame_data).hexdigest(),
            detections=[{"cls": "person", "conf": 0.8, "bbox": [1, 2, 3, 4]}],
            summary="person: 1",
            disclaimer="Decision support only.",
            latency_ms=1,
        )

    monkeypatch.setattr(intelligence, "_analyse_frame", fake_analyse)
    case = create_case(client, examiner)
    response = client.post(
        "/api/cctv/frames",
        json={
            "case_id": case["id"],
            "frame": base64.b64encode(b"fake-jpeg-bytes-" + b"x" * 64).decode(),
            "camera": "gate-01",
        },
        headers=examiner,
    )
    assert response.status_code == 200, response.text
    assert response.json()["detections"][0]["cls"] == "person"


def test_cctv_batch_endpoint_is_bounded(client, examiner, monkeypatch) -> None:
    def fake_analyse(case_id, frame_data, camera, timestamp, db, user):
        return CCTVFrameOut(
            case_id=case_id,
            camera=camera,
            frame_sha256=hashlib.sha256(frame_data).hexdigest(),
            detections=[],
            summary="none",
            disclaimer="Decision support only.",
            latency_ms=1,
        )

    monkeypatch.setattr(intelligence, "_analyse_frame", fake_analyse)
    case = create_case(client, examiner)
    frames = [base64.b64encode(b"frame-" + bytes([index]) * 64).decode() for index in range(3)]
    response = client.post(
        "/api/cctv/batches",
        json={"case_id": case["id"], "camera": "gate-02", "frames": frames},
        headers=examiner,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["frames"]) == 3
    assert body["frames"][0]["camera"] == "gate-02"
    assert "Decision support only" in body["disclaimer"]


def test_distributed_recovery_requeues_stale_jobs(client, examiner, monkeypatch) -> None:
    from datetime import datetime, timedelta, timezone

    from app.db import SessionLocal
    from app.models import AnalysisJob

    case = create_case(client, examiner)
    with IMAGE_FIXTURE.open("rb") as handle:
        evidence = client.post(
            f"/api/cases/{case['id']}/evidence",
            files={"file": ("stale.jpg", handle, "image/jpeg")},
            headers=examiner,
        ).json()
    old = (
        datetime.now(timezone.utc) - timedelta(hours=3)
    ).isoformat().replace("+00:00", "Z")
    with SessionLocal() as db:
        job = AnalysisJob(
            case_id=case["id"],
            evidence_id=evidence["id"],
            module_name="image_verify",
            status="RUNNING",
            params_json="{}",
            queued_at=old,
            started_at=old,
            claimed_by="dead-worker",
        )
        db.add(job)
        db.commit()
        job_id = job.id

    monkeypatch.setattr(worker, "distributed", lambda: True)
    published: list[int] = []
    monkeypatch.setattr(worker, "_publish", published.append)
    assert worker.sweep_interrupted() >= 1
    with SessionLocal() as db:
        recovered = db.get(AnalysisJob, job_id)
        assert recovered is not None
        assert recovered.status == "QUEUED"
        assert recovered.claimed_by is None
    assert job_id in published


def test_timeline_module_builds_events_and_links(tmp_path: Path) -> None:
    from app.pipelines.forensic_timeline import run

    ctx = PipelineContext(
        evidence_id=1,
        case_id=7,
        module="forensic_timeline",
        path=Path("unused"),
        filename="unused",
        mime="video/mp4",
        modality="VIDEO",
        artifact_dir=tmp_path,
        params={
            "case_events": [
                {
                    "evidence_id": 1,
                    "filename": "a.mp4",
                    "sha256": "e" * 64,
                    "captured_at": None,
                    "created_at": "2026-11-30T00:00:00Z",
                    "module": "video_scan",
                    "label": "OBJECTS_DETECTED",
                    "offset_s": 2.0,
                    "summary": "person",
                    "is_current": True,
                },
                {
                    "evidence_id": 2,
                    "filename": "b.wav",
                    "sha256": "f" * 64,
                    "captured_at": None,
                    "created_at": "2026-11-30T00:00:00Z",
                    "module": "audio_scan",
                    "label": "TRANSCRIBED",
                    "offset_s": 3.0,
                    "summary": "speech",
                    "is_current": False,
                },
            ]
        },
    )
    result = run(ctx)
    assert result.label == "TIMELINE_GENERATED"
    assert result.outputs["events_count"] == 2
    assert result.outputs["correlations_count"] == 1
    assert (tmp_path / "timeline.json").exists()


def test_fusion_module_marks_links_as_leads(tmp_path: Path, monkeypatch) -> None:
    from app.pipelines import evidence_fusion

    monkeypatch.setattr(
        evidence_fusion, "chat_complete", lambda *args, **kwargs: "Neutral brief."
    )
    ctx = PipelineContext(
        evidence_id=1,
        case_id=7,
        module="evidence_fusion",
        path=Path("unused"),
        filename="unused",
        mime="video/mp4",
        modality="VIDEO",
        artifact_dir=tmp_path,
        params={
            "case_events": [
                {
                    "evidence_id": 1,
                    "filename": "a.mp4",
                    "sha256": "1" * 64,
                    "captured_at": None,
                    "created_at": "2026-11-30T00:00:00Z",
                    "module": "video_scan",
                    "label": "OBJECTS_DETECTED",
                    "offset_s": 2.0,
                    "summary": "person",
                    "is_current": True,
                },
                {
                    "evidence_id": 2,
                    "filename": "b.wav",
                    "sha256": "2" * 64,
                    "captured_at": None,
                    "created_at": "2026-11-30T00:00:00Z",
                    "module": "audio_scan",
                    "label": "TRANSCRIBED",
                    "offset_s": 2.5,
                    "summary": "speech",
                    "is_current": False,
                },
            ]
        },
    )
    result = evidence_fusion.run(ctx)
    assert result.label == "FUSION_BRIEF_GENERATED"
    assert result.outputs["links"]
    assert all(link["confidence"] is None for link in result.outputs["links"])
    assert result.outputs["brief"] == "Neutral brief."
