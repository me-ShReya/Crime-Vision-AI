"""Single-thread inference worker.

Exactly one thread runs pipelines, forever. SQLite writes are serialised by
that fact, and the API stays responsive because it only ever reads job state.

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

from . import audit, storage
from .config import settings
from .db import SessionLocal
from .models import AnalysisJob, AnalysisResult, Evidence, utcnow
from .pipelines.context import PipelineContext
from .pipelines.registry import get_pipeline

log = logging.getLogger("crimevision.worker")

_jobs: queue.Queue[int] = queue.Queue(maxsize=settings.queue_max)
_thread: threading.Thread | None = None
_stop = threading.Event()


class QueueFull(RuntimeError):
    pass


def depth() -> int:
    return _jobs.qsize()


def enqueue(job_id: int) -> None:
    try:
        _jobs.put_nowait(job_id)
    except queue.Full as exc:
        raise QueueFull("analysis queue is full") from exc


def start() -> None:
    global _thread
    if _thread is not None and _thread.is_alive():
        return
    _stop.clear()
    _thread = threading.Thread(target=_loop, name="inference-worker", daemon=True)
    _thread.start()
    log.info("inference worker started (queue capacity %s)", settings.queue_max)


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
        finally:
            _jobs.task_done()


def _call_with_timeout(module: str, ctx: PipelineContext):
    pipeline = get_pipeline(module)
    seconds = settings.module_timeouts.get(module, 300)
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix=f"pipe-{module}")
    future = executor.submit(pipeline, ctx)
    try:
        return future.result(timeout=seconds)
    except FutureTimeout as exc:
        raise TimeoutError(
            f"{module} exceeded its {seconds}s budget; thread abandoned"
        ) from exc
    finally:
        executor.shutdown(wait=False)


def _run(job_id: int) -> None:
    with SessionLocal() as db:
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

        artifact_dir = storage.artifact_dir(job.case_id, job.evidence_id)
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

        try:
            result = _call_with_timeout(job.module_name, ctx)
        except Exception as exc:  # noqa: BLE001 - surfaced to the examiner
            _fail(db, job, f"{type(exc).__name__}: {exc}")
            return

        envelope = result.envelope()
        artifacts = [
            {
                **artifact,
                "path": f"artifacts/{job.case_id}/{job.evidence_id}/{artifact['name']}",
            }
            for artifact in result.artifacts
        ]

        stored = AnalysisResult(
            job_id=job.id,
            case_id=job.case_id,
            evidence_id=job.evidence_id,
            module_name=job.module_name,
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
            case_id=job.case_id,
            entity_type="analysis_result",
            entity_id=stored.id,
            details={
                "module": job.module_name,
                "label": result.label,
                "latency_ms": result.latency_ms,
                "evidence_id": job.evidence_id,
            },
        )
        db.commit()
        log.info(
            "job %s %s -> %s (%s ms)",
            job.id, job.module_name, result.label, result.latency_ms,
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

    with SessionLocal() as db:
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
