"""Evidence routes: upload, integrity verification, and authenticated streaming."""

from __future__ import annotations

import re
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import audit, storage
from ..config import settings
from ..deps import get_current_user, get_db, require_examiner
from ..models import Case, Evidence, User, utcnow
from ..schemas import EvidenceOut, TextEvidenceIn, VerifyOut
from ..security import sha256_file

router = APIRouter(tags=["evidence"])

MODALITY_FAMILY = {
    "IMAGE": "image",
    "VIDEO": "video",
    "AUDIO": "audio",
    "DNA": "text",
    "DOC": "text",
}


def _to_out(item: Evidence, job_count: int = 0) -> EvidenceOut:
    return EvidenceOut(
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
        job_count=job_count,
    )


def _image_metadata(path: Path) -> tuple[float | None, float | None, str | None]:
    """Best-effort GPS and capture time from EXIF. Never fatal."""
    try:
        from PIL import Image
        from PIL.ExifTags import GPSTAGS

        with Image.open(path) as handle:
            exif = handle.getexif()
            captured = exif.get(36867) or exif.get(306)
            gps_ifd = exif.get_ifd(0x8825)
            if not gps_ifd:
                return None, None, captured

            tags = {GPSTAGS.get(k, k): v for k, v in gps_ifd.items()}

            def _to_degrees(value) -> float | None:
                try:
                    degrees, minutes, seconds = (float(v) for v in value)
                    return degrees + minutes / 60 + seconds / 3600
                except (TypeError, ValueError, ZeroDivisionError):
                    return None

            lat = _to_degrees(tags.get("GPSLatitude"))
            lng = _to_degrees(tags.get("GPSLongitude"))
            if lat is not None and str(tags.get("GPSLatitudeRef", "N")).upper() == "S":
                lat = -lat
            if lng is not None and str(tags.get("GPSLongitudeRef", "E")).upper() == "W":
                lng = -lng
            return lat, lng, captured
    except Exception:  # noqa: BLE001
        return None, None, None


def _persist_evidence(
    case_id: int,
    temp_path: Path,
    total: int,
    declared_mime: str | None,
    requested_modality: str | None,
    filename: str,
    db: Session,
    user: User,
) -> EvidenceOut:
    """Common custody path for uploads and pasted text."""
    with temp_path.open("rb") as source:
        head = source.read(64)
    mime = storage.resolve_mime(head, declared_mime)
    if mime is None:
        raise HTTPException(
            status_code=415, detail="Unsupported or mismatched file type"
        )

    derived_modality = storage.modality_for(mime)
    if requested_modality:
        requested = requested_modality.strip().upper()
        if requested not in MODALITY_FAMILY:
            raise HTTPException(status_code=422, detail="Unknown modality")
        if MODALITY_FAMILY[requested] != storage.FAMILY[mime]:
            raise HTTPException(
                status_code=415,
                detail=f"File content does not match modality {requested}",
            )
        derived_modality = requested

    digest = sha256_file(temp_path)
    duplicate = (
        db.query(Evidence)
        .filter(Evidence.case_id == case_id)
        .filter(Evidence.sha256_hash == digest)
        .one_or_none()
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=409,
            detail=f"Identical file already uploaded as evidence {duplicate.id}",
        )

    stored = storage.store_original(temp_path, digest, mime)
    gps_lat = gps_lng = None
    captured_at = None
    if storage.FAMILY[mime] == "image":
        gps_lat, gps_lng, captured_at = _image_metadata(stored)

    item = Evidence(
        case_id=case_id,
        modality=derived_modality,
        original_filename=Path(filename).name[:255],
        stored_path=storage.relative_to_vault(stored),
        mime_type=mime,
        file_size=total,
        sha256_hash=digest,
        gps_lat=gps_lat,
        gps_lng=gps_lng,
        captured_at=captured_at,
        uploaded_by=user.id,
    )
    try:
        # A second API replica can pass the duplicate check above at the same
        # instant. The unique case/hash index is the final authority.
        with db.begin_nested():
            db.add(item)
            db.flush()
    except IntegrityError:
        existing = (
            db.query(Evidence)
            .filter(Evidence.case_id == case_id)
            .filter(Evidence.sha256_hash == digest)
            .one_or_none()
        )
        raise HTTPException(
            status_code=409,
            detail=(
                f"Identical file already uploaded as evidence {existing.id}"
                if existing is not None
                else "Concurrent evidence upload conflict"
            ),
        ) from None

    audit.record(
        db,
        "evidence.uploaded",
        user_id=user.id,
        case_id=case_id,
        entity_type="evidence",
        entity_id=item.id,
        details={
            "filename": item.original_filename,
            "sha256": digest,
            "bytes": total,
            "mime": mime,
            "modality": derived_modality,
        },
    )
    db.commit()
    db.refresh(item)
    return _to_out(item)


@router.post("/cases/{case_id}/evidence", response_model=EvidenceOut, status_code=201)
async def upload_evidence(
    case_id: int,
    file: UploadFile = File(...),
    modality: str | None = Form(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(require_examiner),
) -> EvidenceOut:
    if db.get(Case, case_id) is None:
        raise HTTPException(status_code=404, detail="Case not found")

    incoming = Path(settings.vault_dir) / "incoming"
    incoming.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(dir=incoming, suffix=".part")
    temp_path = Path(temp_name)

    total = 0
    try:
        with open(handle, "wb") as sink:
            while True:
                chunk = await file.read(1 << 20)
                if not chunk:
                    break
                total += len(chunk)
                if total > settings.max_upload_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"Upload exceeds {settings.max_upload_bytes // (1024 * 1024)} MB",
                    )
                sink.write(chunk)
        if total == 0:
            raise HTTPException(status_code=422, detail="Empty upload")

        return _persist_evidence(
            case_id,
            temp_path,
            total,
            file.content_type,
            modality,
            Path(file.filename or "upload").name,
            db,
            user,
        )
    finally:
        if temp_path.exists():
            temp_path.unlink(missing_ok=True)
        await file.close()


@router.post("/cases/{case_id}/text", response_model=EvidenceOut, status_code=201)
def ingest_pasted_text(
    case_id: int,
    payload: TextEvidenceIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_examiner),
) -> EvidenceOut:
    """Store pasted text as immutable DOC evidence with the same custody trail."""
    if db.get(Case, case_id) is None:
        raise HTTPException(status_code=404, detail="Case not found")
    raw = payload.text.encode("utf-8")
    if len(raw) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="Pasted text is too large")

    incoming = Path(settings.vault_dir) / "incoming"
    incoming.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(dir=incoming, suffix=".part")
    temp_path = Path(temp_name)
    try:
        with open(handle, "wb") as sink:
            sink.write(raw)
        filename = re.sub(r"[^A-Za-z0-9._ -]", "_", payload.title)[:180] or "note"
        out = _persist_evidence(
            case_id,
            temp_path,
            len(raw),
            "text/plain",
            "DOC",
            f"{filename}.txt",
            db,
            user,
        )
        if payload.captured_at:
            item = db.get(Evidence, out.id)
            if item is not None:
                item.captured_at = payload.captured_at[:40]
                db.commit()
                db.refresh(item)
                out = _to_out(item)
        return out
    finally:
        temp_path.unlink(missing_ok=True)


@router.get("/evidence/{evidence_id}", response_model=EvidenceOut)
def get_evidence(
    evidence_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> EvidenceOut:
    item = db.get(Evidence, evidence_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Evidence not found")
    return _to_out(item, job_count=len(item.jobs))


@router.get("/evidence/{evidence_id}/file")
def stream_original(
    evidence_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> FileResponse:
    item = db.get(Evidence, evidence_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Evidence not found")
    try:
        path = storage.resolve_vault_path(item.stored_path)
    except ValueError:
        raise HTTPException(status_code=500, detail="Stored path is invalid") from None
    if not path.exists():
        raise HTTPException(status_code=410, detail="Original file is missing from the vault")

    return FileResponse(
        path,
        media_type=item.mime_type,
        filename=item.original_filename,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.get("/evidence/{evidence_id}/verify", response_model=VerifyOut)
def verify_evidence(
    evidence_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> VerifyOut:
    item = db.get(Evidence, evidence_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Evidence not found")

    try:
        path = storage.resolve_vault_path(item.stored_path)
    except ValueError:
        raise HTTPException(status_code=500, detail="Stored path is invalid") from None
    if not path.exists():
        raise HTTPException(status_code=410, detail="Original file is missing from the vault")

    actual = sha256_file(path)
    status = "MATCH" if actual == item.sha256_hash else "MISMATCH"
    checked_at = utcnow()
    audit.record(
        db,
        "evidence.verified",
        user_id=user.id,
        case_id=item.case_id,
        entity_type="evidence",
        entity_id=item.id,
        details={"status": status, "actual": actual},
    )
    db.commit()

    return VerifyOut(
        evidence_id=item.id,
        expected_sha256=item.sha256_hash,
        actual_sha256=actual,
        status=status,  # type: ignore[arg-type]
        checked_at=checked_at,
    )


@router.get("/evidence/{evidence_id}/artifacts/{name}")
def stream_artifact(
    evidence_id: int,
    name: str,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> FileResponse:
    item = db.get(Evidence, evidence_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Evidence not found")

    try:
        safe = storage.safe_artifact_name(name)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid artifact name") from None

    path = storage.artifact_dir(item.case_id, item.id) / safe
    if not path.exists():
        raise HTTPException(status_code=404, detail="Artifact not found")

    suffix = Path(safe).suffix.lower()
    media = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".json": "application/json",
        ".md": "text/markdown",
        ".txt": "text/plain",
        ".svg": "image/svg+xml",
    }.get(suffix, "application/octet-stream")
    return FileResponse(
        path,
        media_type=media,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )
