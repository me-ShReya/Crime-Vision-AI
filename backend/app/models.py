"""ORM models.

Two deliberate deltas from the blueprint schema:

* ``analysis_jobs.params_json`` carries per-job module parameters (for example
  the second evidence id required by 1:1 face verification). Without it the
  worker cannot express which pair to compare.
* ``analysis_results.artifacts_json`` mirrors the artifact list so the result
  endpoint can enumerate derived files without parsing ``metrics_json``.

Both are additive and nullable-free with safe defaults, so they do not change
any existing contract.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> str:
    """ISO-8601 UTC timestamp, second precision, sortable as text."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('ADMIN','EXAMINER')", name="ck_user_role"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    email: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[str] = mapped_column(Text, nullable=False, default=utcnow)

    cases: Mapped[list["Case"]] = relationship(back_populates="lead_officer")


class Case(Base):
    __tablename__ = "cases"
    __table_args__ = (
        CheckConstraint(
            "status IN ('OPEN','UNDER_REVIEW','CLOSED')", name="ck_case_status"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    case_number: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="OPEN")
    lead_officer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[str] = mapped_column(Text, nullable=False, default=utcnow)
    closed_at: Mapped[str | None] = mapped_column(Text)

    lead_officer: Mapped[User | None] = relationship(back_populates="cases")
    evidence: Mapped[list["Evidence"]] = relationship(
        back_populates="case", order_by="Evidence.id"
    )
    jobs: Mapped[list["AnalysisJob"]] = relationship(back_populates="case")
    results: Mapped[list["AnalysisResult"]] = relationship(back_populates="case")


class Evidence(Base):
    __tablename__ = "evidence"
    __table_args__ = (
        CheckConstraint(
            "modality IN ('IMAGE','VIDEO','AUDIO','DNA','DOC')", name="ck_evidence_modality"
        ),
        UniqueConstraint("case_id", "sha256_hash", name="uq_evidence_case_hash"),
        Index("idx_evidence_case", "case_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), nullable=False)
    modality: Mapped[str] = mapped_column(Text, nullable=False)
    original_filename: Mapped[str] = mapped_column(Text, nullable=False)
    stored_path: Mapped[str] = mapped_column(Text, nullable=False)
    mime_type: Mapped[str] = mapped_column(Text, nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256_hash: Mapped[str] = mapped_column(Text, nullable=False)
    gps_lat: Mapped[float | None] = mapped_column(Float)
    gps_lng: Mapped[float | None] = mapped_column(Float)
    captured_at: Mapped[str | None] = mapped_column(Text)
    uploaded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    uploaded_at: Mapped[str] = mapped_column(Text, nullable=False, default=utcnow)

    case: Mapped[Case] = relationship(back_populates="evidence")
    jobs: Mapped[list["AnalysisJob"]] = relationship(back_populates="evidence")


class AnalysisJob(Base):
    __tablename__ = "analysis_jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('QUEUED','RUNNING','DONE','FAILED')", name="ck_job_status"
        ),
        Index("idx_jobs_status", "status"),
        Index("idx_jobs_queue", "status", "queued_at"),
        # A second API replica must not create a duplicate active job for the
        # same evidence/module pair. DONE/FAILED rows are intentionally exempt.
        Index(
            "uq_jobs_active",
            "evidence_id",
            "module_name",
            unique=True,
            sqlite_where=text("status IN ('QUEUED','RUNNING')"),
            postgresql_where=text("status IN ('QUEUED','RUNNING')"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), nullable=False)
    evidence_id: Mapped[int] = mapped_column(ForeignKey("evidence.id"), nullable=False)
    module_name: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="QUEUED")
    params_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    error: Mapped[str | None] = mapped_column(Text)
    queued_at: Mapped[str] = mapped_column(Text, nullable=False, default=utcnow)
    started_at: Mapped[str | None] = mapped_column(Text)
    claimed_by: Mapped[str | None] = mapped_column(Text)
    finished_at: Mapped[str | None] = mapped_column(Text)

    case: Mapped[Case] = relationship(back_populates="jobs")
    evidence: Mapped[Evidence] = relationship(back_populates="jobs")
    result: Mapped["AnalysisResult | None"] = relationship(
        back_populates="job", uselist=False
    )


class AnalysisResult(Base):
    __tablename__ = "analysis_results"
    __table_args__ = (
        CheckConstraint(
            "review_status IN ('PENDING_REVIEW','VERIFIED_LEAD','DISMISSED')",
            name="ck_result_review_status",
        ),
        Index("idx_results_case", "case_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("analysis_jobs.id"), nullable=False, unique=True
    )
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), nullable=False)
    evidence_id: Mapped[int] = mapped_column(ForeignKey("evidence.id"), nullable=False)
    module_name: Mapped[str] = mapped_column(Text, nullable=False)
    prediction_label: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float | None] = mapped_column(Float)
    metrics_json: Mapped[str] = mapped_column(Text, nullable=False)
    artifact_path: Mapped[str | None] = mapped_column(Text)
    artifacts_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    review_status: Mapped[str] = mapped_column(
        Text, nullable=False, default="PENDING_REVIEW"
    )
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(Text, nullable=False, default=utcnow)

    job: Mapped[AnalysisJob] = relationship(back_populates="result")
    case: Mapped[Case] = relationship(back_populates="results")


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("idx_audit_case", "case_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    case_id: Mapped[int | None] = mapped_column(ForeignKey("cases.id"))
    action: Mapped[str] = mapped_column(Text, nullable=False)
    entity_type: Mapped[str | None] = mapped_column(Text)
    entity_id: Mapped[int | None] = mapped_column(Integer)
    details_json: Mapped[str | None] = mapped_column(Text)
    timestamp: Mapped[str] = mapped_column(Text, nullable=False, default=utcnow)
