"""Case routes."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import audit
from ..deps import get_current_user, get_db, require_examiner
from ..models import AnalysisResult, AuditLog, Case, Evidence, User
from ..schemas import (
    AuditOut,
    CaseDetailOut,
    CaseIn,
    CaseOut,
    CasePatch,
    EvidenceOut,
    UserOut,
)
from ..models import utcnow

router = APIRouter(prefix="/cases", tags=["cases"])


def _counts(db: Session, case_ids: list[int]) -> dict[int, tuple[int, int, int]]:
    if not case_ids:
        return {}
    evidence_counts = dict(
        db.query(Evidence.case_id, func.count(Evidence.id))
        .filter(Evidence.case_id.in_(case_ids))
        .group_by(Evidence.case_id)
        .all()
    )
    result_counts = dict(
        db.query(AnalysisResult.case_id, func.count(AnalysisResult.id))
        .filter(AnalysisResult.case_id.in_(case_ids))
        .group_by(AnalysisResult.case_id)
        .all()
    )
    pending_counts = dict(
        db.query(AnalysisResult.case_id, func.count(AnalysisResult.id))
        .filter(AnalysisResult.case_id.in_(case_ids))
        .filter(AnalysisResult.review_status == "PENDING_REVIEW")
        .group_by(AnalysisResult.case_id)
        .all()
    )
    return {
        case_id: (
            int(evidence_counts.get(case_id, 0)),
            int(result_counts.get(case_id, 0)),
            int(pending_counts.get(case_id, 0)),
        )
        for case_id in case_ids
    }


def _to_out(case: Case, counts: tuple[int, int, int] = (0, 0, 0)) -> CaseOut:
    return CaseOut(
        id=case.id,
        case_number=case.case_number,
        title=case.title,
        summary=case.summary,
        status=case.status,  # type: ignore[arg-type]
        lead_officer_id=case.lead_officer_id,
        lead_officer_name=case.lead_officer.name if case.lead_officer else None,
        created_at=case.created_at,
        closed_at=case.closed_at,
        evidence_count=counts[0],
        result_count=counts[1],
        pending_reviews=counts[2],
    )


def _next_case_number(db: Session) -> str:
    year = datetime.now(timezone.utc).year
    prefix = f"CR-{year}-"
    latest = (
        db.query(Case.case_number)
        .filter(Case.case_number.like(f"{prefix}%"))
        .order_by(Case.case_number.desc())
        .first()
    )
    sequence = 1
    if latest:
        try:
            sequence = int(latest[0].rsplit("-", 1)[1]) + 1
        except (IndexError, ValueError):
            sequence = db.query(func.count(Case.id)).scalar() or 0
            sequence += 1
    return f"{prefix}{sequence:04d}"


@router.get("", response_model=list[CaseOut])
def list_cases(
    status: str | None = Query(default=None, pattern="^(OPEN|UNDER_REVIEW|CLOSED)$"),
    q: str | None = Query(default=None, max_length=80),
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> list[CaseOut]:
    query = db.query(Case)
    if status:
        query = query.filter(Case.status == status)
    if q:
        pattern = f"%{q.strip()}%"
        query = query.filter(
            Case.title.ilike(pattern) | Case.case_number.ilike(pattern)
        )
    cases = query.order_by(Case.created_at.desc()).all()
    counts = _counts(db, [c.id for c in cases])
    return [_to_out(case, counts.get(case.id, (0, 0, 0))) for case in cases]


@router.post("", response_model=CaseOut, status_code=201)
def create_case(
    payload: CaseIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_examiner),
) -> CaseOut:
    case_number = (payload.case_number or "").strip() or _next_case_number(db)
    if db.query(Case).filter(Case.case_number == case_number).first():
        raise HTTPException(status_code=409, detail="Case number already exists")

    lead_id = payload.lead_officer_id or user.id
    if payload.lead_officer_id and db.get(User, payload.lead_officer_id) is None:
        raise HTTPException(status_code=422, detail="Lead officer not found")

    case = Case(
        case_number=case_number,
        title=payload.title.strip(),
        summary=(payload.summary or "").strip() or None,
        lead_officer_id=lead_id,
    )
    db.add(case)
    db.flush()
    audit.record(
        db, "case.created", user_id=user.id, case_id=case.id,
        entity_type="case", entity_id=case.id,
        details={"case_number": case.case_number, "title": case.title},
    )
    db.commit()
    db.refresh(case)
    return _to_out(case)


@router.get("/{case_id}", response_model=CaseDetailOut)
def get_case(
    case_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> CaseDetailOut:
    case = db.get(Case, case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="Case not found")

    evidence = (
        db.query(Evidence)
        .filter(Evidence.case_id == case_id)
        .order_by(Evidence.uploaded_at.desc())
        .all()
    )
    job_counts = dict(
        db.query(Evidence.id, func.count(Evidence.id))
        .join(Evidence.jobs)
        .filter(Evidence.case_id == case_id)
        .group_by(Evidence.id)
        .all()
    )
    counts = _counts(db, [case_id]).get(case_id, (0, 0, 0))
    return CaseDetailOut(
        case=_to_out(case, counts),
        evidence=[
            EvidenceOut(
                id=item.id,
                case_id=item.case_id,
                modality=item.modality,  # type: ignore[arg-type]
                original_filename=item.original_filename,
                mime_type=item.mime_type,
                file_size=item.file_size,
                sha256_hash=item.sha256_hash,
                gps_lat=item.gps_lat,
                gps_lng=item.gps_lng,
                captured_at=item.captured_at,
                uploaded_at=item.uploaded_at,
                job_count=int(job_counts.get(item.id, 0)),
            )
            for item in evidence
        ],
    )


@router.patch("/{case_id}", response_model=CaseOut)
def update_case(
    case_id: int,
    payload: CasePatch,
    db: Session = Depends(get_db),
    user: User = Depends(require_examiner),
) -> CaseOut:
    case = db.get(Case, case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="Case not found")

    changes: dict[str, object] = {}
    if payload.title is not None:
        case.title = payload.title.strip()
        changes["title"] = case.title
    if payload.summary is not None:
        case.summary = payload.summary.strip() or None
        changes["summary"] = "updated"
    if payload.lead_officer_id is not None:
        if db.get(User, payload.lead_officer_id) is None:
            raise HTTPException(status_code=422, detail="Lead officer not found")
        case.lead_officer_id = payload.lead_officer_id
        changes["lead_officer_id"] = payload.lead_officer_id
    if payload.status is not None and payload.status != case.status:
        case.status = payload.status
        case.closed_at = utcnow() if payload.status == "CLOSED" else None
        changes["status"] = payload.status

    if changes:
        audit.record(
            db, "case.updated", user_id=user.id, case_id=case.id,
            entity_type="case", entity_id=case.id, details=changes,
        )
        db.commit()
        db.refresh(case)

    counts = _counts(db, [case_id]).get(case_id, (0, 0, 0))
    return _to_out(case, counts)


@router.get("/{case_id}/audit", response_model=list[AuditOut])
def case_audit(
    case_id: int,
    limit: int = Query(default=200, ge=1, le=1000),
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> list[AuditOut]:
    if db.get(Case, case_id) is None:
        raise HTTPException(status_code=404, detail="Case not found")

    rows = (
        db.query(AuditLog, User)
        .outerjoin(User, User.id == AuditLog.user_id)
        .filter(AuditLog.case_id == case_id)
        .order_by(AuditLog.id.desc())
        .limit(limit)
        .all()
    )
    import json

    return [
        AuditOut(
            id=entry.id,
            user_id=entry.user_id,
            user_name=user.name if user else None,
            case_id=entry.case_id,
            action=entry.action,
            entity_type=entry.entity_type,
            entity_id=entry.entity_id,
            details=json.loads(entry.details_json) if entry.details_json else None,
            timestamp=entry.timestamp,
        )
        for entry, user in rows
    ]
