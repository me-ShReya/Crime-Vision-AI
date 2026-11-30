"""Bounded, scale-configurable inference worker.

Pipelines run in a small pool of daemon threads. SQLite writes are serialised by
a lock so multiple workers can share one vault without corrupting custody
records. Calls into the same model are serialised by a per-module lock, which
keeps lazily loaded torch/Whisper/YOLO singletons thread-safe while letting
different modules run in parallel.

A timed-out pipeline is abandoned rather than killed: Python cannot safely kill
a thread mid-inference. The leak is bounded by the module cap and logged.
"""

from __future__ import annotations

import json
import logging
import queue
import threading
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from . import audit, storage
from .config import settings
from .db import SessionLocal
from .models import AnalysisJob, AnalysisResult, Evidence, utcnow
from .pipelines.context import PipelineContext
from .pipelines.registry import get_pipeline

log = logging.getLogger("crimevision.worker")

_jobs: queue.Queue[int] = queue.Queue(maxsize=settings.queue_max)
_threads: list[threading.Thread] = []
_stop = threading.Event()
_db_lock = threading.RLock()
_locks_guard = threading.Lock()
_module_locks: dict[str, threading.Lock] = {}
_stats = {"completed": 0, "failed": 0}

CORRELATION_MODULES = {"forensic_timeline", "evidence_fusion"}


class QueueFull(RuntimeError):
    pass


def depth() -> int:
    return _jobs.qsize()


def stats() -> dict[str, int]:
    return dict(_stats)


def active_workers() -> int:
    return sum(1 for thread in _threads if thread.is_alive())


def module_locks() -> dict[str, bool]:
    with _locks_guard:
        return {name: lock.locked() for name, lock in _module_locks.items()}


def _lock_for(module: str) -> threading.Lock:
    with _locks_guard:
        return _module_locks.setdefault(module, threading.Lock())


def enqueue(job_id: int) -> None:
    try:
        _jobs.put_nowait(job_id)
    except queue.Full as exc:
        raise QueueFull("analysis queue is full") from exc


def start() -> None:
    if active_workers() > 0:
        return
    _stop.clear()
    count = max(1, settings.worker_threads)
    for index in range(count):
        thread = threading.Thread(
            target=_loop, name=f"inference-worker-{index + 1}", daemon=True
        )
        thread.start()
        _threads.append(thread)
    log.info(
        "inference worker started (%s thread(s), queue capacity %s)", count, settings.queue_max
    )


def stop() -> None:
    _stop.set()


def _loop() -> None:
    while not _stop.is_set():
        try:
            job_id = _jobs.get(timeout=0.5)
        except queue.Empty:
            continue
        try:
            _run(job_id)
        except Exception:  # noqa: BLE001 - the loop must never die
            log.exception("unhandled worker error for job %s", job_id)
            with _locks_guard:
                _stats["failed"] += 1
        finally:
            _jobs.task_done()


def _call_with_timeout(module: str, ctx: PipelineContext):
    pipeline = get_pipeline(module)
    seconds = settings.module_timeouts.get(module, 300)
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix=f"pipe-{module}")
    # Model singletons are process-wide. Serialise each module so a second
    # worker cannot load or mutate the same checkpoint mid-inference.
    with _lock_for(module):
        try:
            future = executor.submit(pipeline, ctx)
            try:
                return future.result(timeout=seconds)
            except FutureTimeout as exc:
                raise TimeoutError(
                    f"{module} exceeded its {seconds}s budget; thread abandoned"
                ) from exc
        finally:
            executor.shutdown(wait=False)


def _shorten(value: Any, limit: int = 400) -> str:
    text = value if isinstance(value, str) else json.dumps(value, default=str)
    return text[:limit]


def _result_summary(module: str, outputs: dict[str, Any]) -> str:
    """Compact, human-readable digest for the correlation modules."""
    if module == "audio_scan":
        transcript = _shorten(outputs.get("transcript") or "", 220)
        return (
            f"language={outputs.get('language')}; "
            f"segments={len(outputs.get('segments') or [])}; "
            f"synthetic_suspicion={outputs.get('synthetic_suspicion')}; "
            f"transcript={transcript}"
        )
    if module in {"video_scan", "scene_3d"}:
        classes = outputs.get("classes") or outputs.get("object_counts") or {}
        flagged = len(outputs.get("flagged_frames") or [])
        return (
            f"frames={outputs.get('frames_sampled')}; "
            f"objects={_shorten(classes, 200)}; flagged={flagged}"
        )
    if module == "scene_describe":
        captions = outputs.get("captions") or []
        if captions and isinstance(captions[0], dict):
            first = captions[0].get("caption", "")
        else:
            first = captions[0] if captions else ""
        return f"captions={len(captions)}; first={_shorten(first, 220)}"
    if module == "text_scan":
        return (
            f"summary={_shorten(outputs.get('summary') or '', 220)}; "
            f"keywords={_shorten(outputs.get('keywords') or [], 120)}"
        )
    if module == "genetic_screen":
        return f"screen={_shorten(outputs, 240)}"
    if module in {"image_verify", "identity_match", "face_match"}:
        return f"scores={_shorten(outputs.get('scores') or outputs, 240)}"
    return _shorten(outputs, 260)


def _first_offset(outputs: dict[str, Any]) -> float | None:
    for key in ("t", "offset_s"):
        value = outputs.get(key)
        if isinstance(value, (int, float)):
            return round(float(value), 2)
    timeline = outputs.get("timeline") or outputs.get("captions") or []
    if timeline and isinstance(timeline[0], dict):
        for key in ("t", "start", "timestamp"):
            value = timeline[0].get(key)
            if isinstance(value, (int, float)):
                return round(float(value), 2)
    segments = outputs.get("segments") or []
    if segments and isinstance(segments[0], dict):
        value = segments[0].get("start")
        if isinstance(value, (int, float)):
            return round(float(value), 2)
    return None


def _case_events(db, case_id: int, evidence_id: int) -> list[dict[str, Any]]:
    """Read-only cross-evidence digest used by timeline and fusion modules."""
    rows = (
        db.query(AnalysisResult)
        .filter(AnalysisResult.case_id == case_id)
        .order_by(AnalysisResult.id)
        .limit(80)
        .all()
    )
    evidence_rows = {
        item.id: item
        for item in db.query(Evidence).filter(Evidence.case_id == case_id).all()
    }
    events: list[dict[str, Any]] = []
    for row in rows:
        try:
            envelope = json.loads(row.metrics_json or "{}")
        except (TypeError, ValueError):
            envelope = {}
        outputs = envelope.get("outputs") if isinstance(envelope, dict) else {}
        outputs = outputs if isinstance(outputs, dict) else {}
        evidence = evidence_rows.get(row.evidence_id)
        events.append(
            {
                "result_id": row.id,
                "evidence_id": row.evidence_id,
                "filename": evidence.original_filename if evidence else "unknown",
                "sha256": evidence.sha256_hash if evidence else "unknown",
                "captured_at": evidence.captured_at if evidence else None,
                "created_at": row.created_at,
                "module": row.module_name,
                "label": row.prediction_label,
                "review_status": row.review_status,
                "offset_s": _first_offset(outputs),
                "summary": _result_summary(row.module_name, outputs),
                "is_current": row.evidence_id == evidence_id,
            }
        )
    return events


def _run(job_id: int) -> None:
    # --- transaction 1: claim the job and build an immutable input context ---
    with _db_lock, SessionLocal() as db:
        job = db.get(AnalysisJob, job_id)
        if job is None or job.status != "QUEUED":
            return

        job.status = "RUNNING"
        job.started_at = utcnow()
        db.commit()

        evidence = db.get(Evidence, job.evidence_id)
        if evidence is None:
            _fail(db, job, "evidence row disappeared")
            return

        params = json.loads(job.params_json or "{}")
        pair = None
        if params.get("pair_evidence_id"):
            pair = db.get(Evidence, int(params["pair_evidence_id"]))
            if pair is None:
                _fail(db, job, "paired evidence row disappeared")
                return

        if job.module_name in CORRELATION_MODULES:
            params["case_events"] = _case_events(db, job.case_id, job.evidence_id)

        artifact_dir = storage.artifact_dir(job.case_id, job.evidence_id)
        artifact_dir.mkdir(parents=True, exist_ok=True)
        ctx = PipelineContext(
            evidence_id=evidence.id,
            case_id=evidence.case_id,
            module=job.module_name,
            path=storage.resolve_vault_path(evidence.stored_path),
            filename=evidence.original_filename,
            mime=evidence.mime_type,
            modality=evidence.modality,
            artifact_dir=artifact_dir,
            pair_path=storage.resolve_vault_path(pair.stored_path) if pair else None,
            pair_filename=pair.original_filename if pair else None,
            params=params,
        )
        case_id = job.case_id
        evidence_id = job.evidence_id
        module_name = job.module_name

    # --- inference: no database session is held while models are running ---
    try:
        result = _call_with_timeout(module_name, ctx)
    except Exception as exc:  # noqa: BLE001 - surfaced to the examiner
        with _db_lock, SessionLocal() as db:
            job = db.get(AnalysisJob, job_id)
            if job is not None:
                _fail(db, job, f"{type(exc).__name__}: {exc}")
        with _locks_guard:
            _stats["failed"] += 1
        return

    envelope = result.envelope()
    artifacts = [
        {
            **artifact,
            "path": f"artifacts/{case_id}/{evidence_id}/{artifact['name']}",
        }
        for artifact in result.artifacts
    ]

    # --- transaction 2: persist the derived result and audit it ---
    with _db_lock, SessionLocal() as db:
        job = db.get(AnalysisJob, job_id)
        if job is None:
            return
        stored = AnalysisResult(
            job_id=job.id,
            case_id=case_id,
            evidence_id=evidence_id,
            module_name=module_name,
            prediction_label=result.label or None,
            confidence=result.confidence,
            metrics_json=json.dumps(envelope, default=str),
            artifact_path=artifacts[0]["path"] if artifacts else None,
            artifacts_json=json.dumps(artifacts, default=str),
        )
        db.add(stored)
        job.status = "DONE"
        job.finished_at = utcnow()
        job.error = None
        db.flush()
        audit.record(
            db,
            "analysis.completed",
            case_id=case_id,
            entity_type="analysis_result",
            entity_id=stored.id,
            details={
                "module": module_name,
                "label": result.label,
                "latency_ms": result.latency_ms,
                "evidence_id": evidence_id,
            },
        )
        db.commit()
        with _locks_guard:
            _stats["completed"] += 1
    log.info(
        "job %s %s -> %s (%s ms)", job_id, module_name, result.label, result.latency_ms
    )


def _fail(db, job: AnalysisJob, message: str) -> None:
    job.status = "FAILED"
    job.error = message[:2000]
    job.finished_at = utcnow()
    audit.record(
        db,
        "analysis.failed",
        case_id=job.case_id,
        entity_type="analysis_job",
        entity_id=job.id,
        details={"module": job.module_name, "error": message[:500]},
    )
    db.commit()
    log.warning("job %s failed: %s", job.id, message)


def run_now(job_id: int) -> None:
    """Run a queued job synchronously.

    Used by the seed script and tests so they do not need a live worker thread.
    """
    _run(job_id)


def sweep_interrupted() -> int:
    """Mark jobs that were RUNNING when the process died as FAILED."""
    cutoff = (
        datetime.now(timezone.utc)
        - timedelta(seconds=2 * max(settings.module_timeouts.values()))
    ).replace(microsecond=0).isoformat().replace("+00:00", "Z")

    with _db_lock, SessionLocal() as db:
        stale = (
            db.query(AnalysisJob)
            .filter(AnalysisJob.status == "RUNNING")
            .filter(AnalysisJob.started_at.is_not(None))
            .filter(AnalysisJob.started_at < cutoff)
            .all()
        )
        for job in stale:
            job.status = "FAILED"
            job.error = "interrupted: the process restarted while this job was running"
            job.finished_at = utcnow()
            audit.record(
                db,
                "analysis.failed",
                case_id=job.case_id,
                entity_type="analysis_job",
                entity_id=job.id,
                details={"reason": "interrupted"},
            )
        if stale:
            db.commit()
        return len(stale)
