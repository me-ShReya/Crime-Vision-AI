"""Analysis routes: queue jobs, poll them, read and review results."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import audit, worker
from ..config import settings
from ..deps import get_current_user, get_db, require_examiner
from ..models import AnalysisJob, AnalysisResult, Case, Evidence, User, utcnow
from ..pipelines.registry import available
from ..schemas import AnalyzeIn, AnalyzeOut, JobOut, ResultOut, ReviewIn

router = APIRouter(tags=["analysis"])

# Identity is the only module that accepts more than one modality. Keep this
# map next to the registry-derived whitelist in schemas.py so both stay honest.
MODULE_MODALITIES: dict[str, tuple[str, ...]] = {
    "image_verify": ("IMAGE",),
    "face_match": ("IMAGE",),
    "video_scan": ("VIDEO",),
    "action_scan": ("VIDEO",),
    "audio_scan": ("AUDIO",),
    "genetic_screen": ("DNA",),
    "identity_match": ("IMAGE", "VIDEO", "AUDIO"),
    "scene_describe": ("IMAGE", "VIDEO"),
    "scene_3d": ("VIDEO",),
    "text_scan": ("DOC",),
    "forensic_timeline": ("IMAGE", "VIDEO", "AUDIO", "DNA", "DOC"),
    "evidence_fusion": ("IMAGE", "VIDEO", "AUDIO", "DNA", "DOC"),
}

ALL_MODALITIES = ("IMAGE", "VIDEO", "AUDIO", "DNA", "DOC")


def _job_out(job: AnalysisJob) -> JobOut:
    return JobOut(
        id=job.id,
        case_id=job.case_id,
        evidence_id=job.evidence_id,
        module_name=job.module_name,
        status=job.status,  # type: ignore[arg-type]
        error=job.error,
        queued_at=job.queued_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
        result_id=job.result.id if job.result else None,
    )


def _result_out(item: AnalysisResult) -> ResultOut:
    return ResultOut(
        id=item.id,
        job_id=item.job_id,
        case_id=item.case_id,
        evidence_id=item.evidence_id,
        module_name=item.module_name,
        prediction_label=item.prediction_label,
        confidence=item.confidence,
        review_status=item.review_status,  # type: ignore[arg-type]
        reviewed_by=item.reviewed_by,
        reviewed_at=item.reviewed_at,
        created_at=item.created_at,
        metrics=json.loads(item.metrics_json or "{}"),
        artifacts=json.loads(item.artifacts_json or "[]"),
    )


def _submit(
    payload: AnalyzeIn,
    db: Session,
    user: User,
) -> AnalyzeOut:
    evidence = db.get(Evidence, payload.evidence_id)
    if evidence is None:
        raise HTTPException(status_code=404, detail="Evidence not found")

    case = db.get(Case, evidence.case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="Case not found")
    if case.status == "CLOSED":
        raise HTTPException(status_code=409, detail="Case is closed")

    for module in payload.modules:
        expected = MODULE_MODALITIES[module]
        if evidence.modality not in expected:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"{module} requires {'/'.join(expected)} evidence, "
                    f"got {evidence.modality}"
                ),
            )

    if "face_match" in payload.modules:
        if payload.pair_evidence_id is None:
            raise HTTPException(
                status_code=422,
                detail="face_match requires pair_evidence_id",
            )
        pair = db.get(Evidence, payload.pair_evidence_id)
        if pair is None:
            raise HTTPException(status_code=404, detail="Paired evidence not found")
        if pair.case_id != evidence.case_id:
            raise HTTPException(
                status_code=422, detail="Paired evidence belongs to another case"
            )
        if pair.modality != "IMAGE":
            raise HTTPException(
                status_code=422, detail="Paired evidence must be an image"
            )
        if pair.id == evidence.id:
            raise HTTPException(
                status_code=422, detail="Paired evidence must be a different item"
            )

    if worker.depth() + len(payload.modules) > settings.queue_max:
        raise HTTPException(
            status_code=429,
            detail="Analysis queue is full; retry when running jobs finish",
        )

    job_ids: list[int] = []
    for module in payload.modules:
        # The partial unique index is the final authority when two API replicas
        # submit the same evidence/module pair at the same instant.
        try:
            with db.begin_nested():
                job = AnalysisJob(
                    case_id=evidence.case_id,
                    evidence_id=evidence.id,
                    module_name=module,
                    status="QUEUED",
                    params_json=json.dumps(
                        {
                            **payload.params,
                            **(
                                {"pair_evidence_id": payload.pair_evidence_id}
                                if module == "face_match"
                                else {}
                            ),
                        }
                    ),
                )
                db.add(job)
                db.flush()
        except IntegrityError:
            existing = (
                db.query(AnalysisJob)
                .filter(AnalysisJob.evidence_id == evidence.id)
                .filter(AnalysisJob.module_name == module)
                .filter(AnalysisJob.status.in_(("QUEUED", "RUNNING")))
                .order_by(AnalysisJob.id.desc())
                .first()
            )
            if existing is None:
                raise HTTPException(
                    status_code=409, detail="Concurrent analysis submission conflict"
                ) from None
            job_ids.append(existing.id)
            continue

        job_ids.append(job.id)
        audit.record(
            db,
            "analysis.queued",
            user_id=user.id,
            case_id=evidence.case_id,
            entity_type="analysis_job",
            entity_id=job.id,
            details={
                "module": module,
                "evidence_id": evidence.id,
                "pair_evidence_id": payload.pair_evidence_id,
            },
        )

    db.commit()

    for job_id in job_ids:
        try:
            worker.enqueue(job_id)
        except worker.QueueFull:
            # The job stays QUEUED and the startup sweep will not touch it, so
            # mark it failed rather than leaving a silent gap.
            job = db.get(AnalysisJob, job_id)
            if job is not None and job.status == "QUEUED":
                job.status = "FAILED"
                job.error = "queue full before the job could start"
                job.finished_at = utcnow()
                db.commit()
            raise HTTPException(status_code=429, detail="Analysis queue is full") from None

    return AnalyzeOut(job_ids=job_ids)


@router.post("/analyze", response_model=AnalyzeOut, status_code=202)
def analyze(
    payload: AnalyzeIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_examiner),
) -> AnalyzeOut:
    return _submit(payload, db, user)


@router.post("/analyze/live", response_model=AnalyzeOut, status_code=202)
def analyze_live(
    payload: AnalyzeIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_examiner),
) -> AnalyzeOut:
    """Explicit live-inference path used by the demo.

    Replay mode only short-circuits the default endpoint; this one always runs
    the real pipeline so a live run cannot be faked by a stale fixture.
    """
    return _submit(payload, db, user)


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(
    job_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> JobOut:
    job = db.get(AnalysisJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return _job_out(job)


@router.get("/jobs", response_model=list[JobOut])
def list_jobs(
    evidence_id: int | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> list[JobOut]:
    query = db.query(AnalysisJob)
    if evidence_id is not None:
        query = query.filter(AnalysisJob.evidence_id == evidence_id)
    jobs = query.order_by(AnalysisJob.id.desc()).limit(limit).all()
    return [_job_out(job) for job in jobs]


@router.get("/cases/{case_id}/results", response_model=list[ResultOut])
def case_results(
    case_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> list[ResultOut]:
    if db.get(Case, case_id) is None:
        raise HTTPException(status_code=404, detail="Case not found")
    rows = (
        db.query(AnalysisResult)
        .filter(AnalysisResult.case_id == case_id)
        .order_by(AnalysisResult.id.desc())
        .all()
    )
    return [_result_out(row) for row in rows]


@router.get("/results/{result_id}", response_model=ResultOut)
def get_result(
    result_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> ResultOut:
    item = db.get(AnalysisResult, result_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Result not found")
    return _result_out(item)


@router.patch("/results/{result_id}/review", response_model=ResultOut)
def review_result(
    result_id: int,
    payload: ReviewIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_examiner),
) -> ResultOut:
    item = db.get(AnalysisResult, result_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Result not found")

    previous = item.review_status
    item.review_status = payload.review_status
    item.reviewed_by = user.id
    item.reviewed_at = utcnow()
    audit.record(
        db,
        "result.reviewed",
        user_id=user.id,
        case_id=item.case_id,
        entity_type="analysis_result",
        entity_id=item.id,
        details={"from": previous, "to": payload.review_status},
    )
    db.commit()
    db.refresh(item)
    return _result_out(item)


@router.get("/system/modules")
def list_modules(_user: User = Depends(get_current_user)) -> dict:
    return {
        "modules": [
            {"name": name, "modality": modality}
            for name in available()
            for modality in MODULE_MODALITIES[name]
        ]
    }
