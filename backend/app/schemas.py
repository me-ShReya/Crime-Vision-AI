"""Pydantic request and response models.

These mirror the frontend's ``api/types.ts``. Keep them in sync when either
side changes.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .config import settings
from .pipelines.registry import available

Role = Literal["ADMIN", "EXAMINER"]
CaseStatus = Literal["OPEN", "UNDER_REVIEW", "CLOSED"]
Modality = Literal["IMAGE", "VIDEO", "AUDIO", "DNA", "DOC"]
JobStatus = Literal["QUEUED", "RUNNING", "DONE", "FAILED"]
ReviewStatus = Literal["PENDING_REVIEW", "VERIFIED_LEAD", "DISMISSED"]

# Derive the API whitelist from the pipeline registry so a registered module
# can never be accepted by the worker but rejected by request validation.
MODULES = available()


# --- auth -------------------------------------------------------------------


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)

    @field_validator("email")
    @classmethod
    def _normalise_email(cls, value: str) -> str:
        value = value.strip().lower()
        if "@" not in value:
            raise ValueError("invalid email address")
        return value


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: str
    role: Role


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


# --- cases ------------------------------------------------------------------


class CaseIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    summary: str | None = Field(default=None, max_length=4000)
    case_number: str | None = Field(default=None, max_length=40)
    lead_officer_id: int | None = None


class CasePatch(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=200)
    summary: str | None = Field(default=None, max_length=4000)
    status: CaseStatus | None = None
    lead_officer_id: int | None = None


class CaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    case_number: str
    title: str
    summary: str | None
    status: CaseStatus
    lead_officer_id: int | None
    lead_officer_name: str | None = None
    created_at: str
    closed_at: str | None
    evidence_count: int = 0
    result_count: int = 0
    pending_reviews: int = 0


# --- evidence ---------------------------------------------------------------


class EvidenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    case_id: int
    modality: Modality
    original_filename: str
    mime_type: str
    file_size: int
    sha256_hash: str
    gps_lat: float | None
    gps_lng: float | None
    captured_at: str | None
    uploaded_at: str
    job_count: int = 0


class VerifyOut(BaseModel):
    evidence_id: int
    expected_sha256: str
    actual_sha256: str
    status: Literal["MATCH", "MISMATCH"]
    checked_at: str


class CaseDetailOut(BaseModel):
    case: CaseOut
    evidence: list[EvidenceOut]


# --- analysis ---------------------------------------------------------------


class AnalyzeIn(BaseModel):
    evidence_id: int
    modules: list[str] = Field(min_length=1, max_length=len(MODULES))
    pair_evidence_id: int | None = None
    # Module-specific options. Kept as a free-form dict so a new module does
    # not require a new request field; individual modules validate their keys.
    params: dict[str, Any] = Field(default_factory=dict)

    @field_validator("modules")
    @classmethod
    def _known_modules(cls, value: list[str]) -> list[str]:
        cleaned = list(dict.fromkeys(value))
        unknown = [m for m in cleaned if m not in MODULES]
        if unknown:
            raise ValueError(f"unknown modules: {', '.join(unknown)}")
        return cleaned


class AnalyzeOut(BaseModel):
    job_ids: list[int]
    status: str = "QUEUED"


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    case_id: int
    evidence_id: int
    module_name: str
    status: JobStatus
    error: str | None
    queued_at: str
    started_at: str | None
    finished_at: str | None
    result_id: int | None = None


class ResultOut(BaseModel):
    id: int
    job_id: int
    case_id: int
    evidence_id: int
    module_name: str
    prediction_label: str | None
    confidence: float | None
    review_status: ReviewStatus
    reviewed_by: int | None
    reviewed_at: str | None
    created_at: str
    metrics: dict[str, Any]
    artifacts: list[dict[str, Any]]


class ReviewIn(BaseModel):
    review_status: Literal["VERIFIED_LEAD", "DISMISSED"]


# --- audit ------------------------------------------------------------------


class AuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int | None
    user_name: str | None = None
    case_id: int | None
    action: str
    entity_type: str | None
    entity_id: int | None
    details: dict[str, Any] | None = None
    timestamp: str


# --- system -----------------------------------------------------------------


class ModelOut(BaseModel):
    module: str
    name: str
    provenance: str
    device: str
    latency_ms: int | None
    notes: str


class HealthOut(BaseModel):
    status: Literal["ok", "degraded"]
    database: bool
    vault_writable: bool
    queue_depth: int
    demo_mode: str
    version: str


class ReportOut(BaseModel):
    case_id: int
    artifact_id: str
    filename: str
    sha256: str
    generated_at: str
    bytes: int


# --- extended capabilities ---------------------------------------------------


class TextEvidenceIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=20000)
    captured_at: str | None = Field(default=None, max_length=40)


class ChatMessageIn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class ChatIn(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    history: list[ChatMessageIn] = Field(default_factory=list, max_length=12)
    evidence_ids: list[int] = Field(default_factory=list, max_length=20)


class ChatOut(BaseModel):
    answer: str
    model: str
    provenance: str
    sources: list[dict[str, Any]]
    disclaimer: str
    latency_ms: int


class TimelineEventOut(BaseModel):
    timestamp: str
    evidence_id: int
    filename: str
    module: str
    label: str | None
    summary: str
    sha256: str


class TimelineOut(BaseModel):
    events: list[TimelineEventOut]
    correlations: list[dict[str, Any]]
    disclaimer: str


class CCTVFrameIn(BaseModel):
    case_id: int
    # Base64-encoded JPEG. Frames are transient: they are never written as
    # originals and never replace the evidence vault.
    frame: str = Field(min_length=32, max_length=8 * 1024 * 1024)
    camera: str = Field(default="camera-01", min_length=1, max_length=80)
    timestamp: str | None = Field(default=None, max_length=40)


class CCTVFrameOut(BaseModel):
    case_id: int
    camera: str
    frame_sha256: str
    detections: list[dict[str, Any]]
    summary: str
    disclaimer: str
    latency_ms: int


class CCTVFrameBatchIn(BaseModel):
    case_id: int
    frames: list[str] = Field(
        min_length=1, max_length=settings.cctv_max_frames_per_batch
    )
    camera: str = Field(default="camera-01", min_length=1, max_length=80)
    timestamp: str | None = Field(default=None, max_length=40)


class CCTVFrameBatchOut(BaseModel):
    case_id: int
    camera: str
    frames: list[CCTVFrameOut]
    disclaimer: str
    total_latency_ms: int


class DeploymentOut(BaseModel):
    configured_workers: int
    active_workers: int
    queue_capacity: int
    queue_depth: int
    completed: int
    failed: int
    model_locks: dict[str, bool]
    mode: str = "local"
    broker: str = "in-process"
    database: str = "sqlite"
    worker_id: str = "local"
    shared_vault: bool = False
    disclaimer: str
