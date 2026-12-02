"""Dossier generation routes."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from .. import audit, storage
from ..config import settings
from ..deps import get_current_user, get_db, require_examiner
from ..models import AnalysisResult, AuditLog, Case, Evidence, User
from ..pipelines.report_pdf import build_report
from ..schemas import ReportOut

router = APIRouter(tags=["reports"])

_ARTIFACT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")


@router.post("/cases/{case_id}/report", response_model=ReportOut)
def generate_report(
    case_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_examiner),
) -> ReportOut:
    case = db.get(Case, case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="Case not found")

    evidence_rows = (
        db.query(Evidence)
        .filter(Evidence.case_id == case_id)
        .order_by(Evidence.id)
        .all()
    )
    result_rows = (
        db.query(AnalysisResult)
        .filter(AnalysisResult.case_id == case_id)
        .order_by(AnalysisResult.id)
        .all()
    )
    audit_rows = (
        db.query(AuditLog, User)
        .outerjoin(User, User.id == AuditLog.user_id)
        .filter(AuditLog.case_id == case_id)
        .order_by(AuditLog.id.desc())
        .limit(60)
        .all()
    )

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    directory = Path(settings.vault_dir) / "artifacts" / str(case_id) / "report"
    directory.mkdir(parents=True, exist_ok=True)
    filename = f"{case.case_number}-dossier-{stamp}.pdf"
    output = directory / filename

    summary = build_report(
        case={
            "case_number": case.case_number,
            "title": case.title,
            "summary": case.summary,
            "status": case.status,
            "lead_officer_name": case.lead_officer.name if case.lead_officer else None,
        },
        evidence=[
            {
                "id": item.id,
                "original_filename": item.original_filename,
                "modality": item.modality,
                "file_size": item.file_size,
                "sha256_hash": item.sha256_hash,
            }
            for item in evidence_rows
        ],
        results=[
            {
                "id": item.id,
                "evidence_id": item.evidence_id,
                "module_name": item.module_name,
                "prediction_label": item.prediction_label,
                "confidence": item.confidence,
                "review_status": item.review_status,
                "metrics": json.loads(item.metrics_json or "{}"),
                "artifacts": json.loads(item.artifacts_json or "[]"),
            }
            for item in result_rows
        ],
        audit=[
            {
                "timestamp": entry.timestamp,
                "user_name": actor.name if actor else "system",
                "action": entry.action,
                "entity_type": entry.entity_type,
                "entity_id": entry.entity_id,
            }
            for entry, actor in audit_rows
        ],
        output_path=output,
        vault=storage.vault_root(),
        generated_by=f"{user.name} ({'Builder' if user.role == 'EXAMINER' else user.role})",
    )

    audit.record(
        db,
        "report.generated",
        user_id=user.id,
        case_id=case_id,
        entity_type="report",
        details={"filename": filename, "sha256": summary["sha256"]},
    )
    db.commit()

    return ReportOut(
        case_id=case_id,
        artifact_id=filename,
        filename=filename,
        sha256=summary["sha256"],
        generated_at=summary["generated_at"],
        bytes=summary["bytes"],
    )


@router.get("/cases/{case_id}/report/{artifact_id}")
def download_report(
    case_id: int,
    artifact_id: str,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> FileResponse:
    if db.get(Case, case_id) is None:
        raise HTTPException(status_code=404, detail="Case not found")
    if not _ARTIFACT_ID.match(artifact_id):
        raise HTTPException(status_code=400, detail="Invalid report id")

    path = Path(settings.vault_dir) / "artifacts" / str(case_id) / "report" / artifact_id
    if not path.exists():
        raise HTTPException(status_code=404, detail="Report not found")

    return FileResponse(
        path,
        media_type="application/pdf",
        filename=artifact_id,
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"},
    )
