"""Case intelligence endpoints: grounded chat, timeline, and CCTV frames.

All outputs are decision support. Chat is grounded in stored case results using
a local model; CCTV frames are analysed transiently and only derived event
metadata is persisted, never the video frames themselves.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import logging
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from .. import audit, worker
from ..config import settings
from ..db import SessionLocal
from ..deps import get_db, require_examiner
from ..models import Case, Evidence, User
from ..pipelines.context import PipelineContext
from ..pipelines.forensic_timeline import _event_time
from ..pipelines.local_models import chat_complete
from ..pipelines.video_scan import _detect, _yolo
from ..schemas import (
    CCTVFrameBatchIn,
    CCTVFrameBatchOut,
    CCTVFrameIn,
    CCTVFrameOut,
    ChatIn,
    ChatOut,
    TimelineEventOut,
    TimelineOut,
)
from ..security import decode_access_token

router = APIRouter(tags=["intelligence"])
log = logging.getLogger("crimevision.chat")

DISCLAIMER = (
    "Decision support only. Outputs require review by a qualified examiner "
    "and are not a determination of fact, identity, intent, or guilt."
)


def _case_context(
    db: Session,
    case_id: int,
    evidence_ids: list[int] | None = None,
) -> list[dict[str, Any]]:
    events = worker._case_events(db, case_id, 0)
    selected = set(evidence_ids or [])
    if selected:
        events = [item for item in events if item.get("evidence_id") in selected]
        for evidence_id in selected:
            if any(item.get("evidence_id") == evidence_id for item in events):
                continue
            evidence = db.get(Evidence, evidence_id)
            if evidence is not None and evidence.case_id == case_id:
                events.append(
                    {
                        "evidence_id": evidence.id,
                        "filename": evidence.original_filename,
                        "sha256": evidence.sha256_hash,
                        "captured_at": evidence.captured_at,
                        "created_at": evidence.uploaded_at,
                        "module": "evidence_only",
                        "label": None,
                        "offset_s": None,
                        "summary": (
                            f"{evidence.modality} original on file; SHA-256 "
                            f"{evidence.sha256_hash[:12]}…; no analysis result yet."
                        ),
                        "is_current": False,
                    }
                )
    return events


def _digest(events: list[dict[str, Any]]) -> str:
    if not events:
        return "No completed analysis results are available for this case."
    lines = []
    for item in events[:60]:
        lines.append(
            f"evidence {item.get('evidence_id')} ({item.get('filename')}) "
            f"{item.get('module')}: {str(item.get('summary') or '')[:300]}"
        )
    return "\n".join(lines)


@router.post("/cases/{case_id}/chat", response_model=ChatOut)
def case_chat(
    case_id: int,
    payload: ChatIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_examiner),
) -> ChatOut:
    if db.get(Case, case_id) is None:
        raise HTTPException(status_code=404, detail="Case not found")
    for evidence_id in payload.evidence_ids:
        evidence = db.get(Evidence, evidence_id)
        if evidence is None or evidence.case_id != case_id:
            raise HTTPException(
                status_code=422, detail="Chat evidence must belong to this case"
            )

    events = _case_context(db, case_id, payload.evidence_ids)
    started = time.perf_counter()
    try:
        answer = chat_complete(
            payload.question,
            _digest(events),
            [item.model_dump() for item in payload.history],
        )
    except Exception as exc:  # noqa: BLE001 - return a useful local-model error
        log.exception("local chat model failed for case %s", case_id)
        raise HTTPException(
            status_code=503,
            detail=(
                "The local chat model could not answer. Check that the Qwen "
                "checkpoint is present under backend/weights/hf and that the "
                "API container has the CPU PyTorch/torchaudio runtime. "
                "No cloud fallback is used."
            ),
        ) from exc
    latency_ms = int((time.perf_counter() - started) * 1000)
    audit.record(
        db,
        "case.chat",
        user_id=user.id,
        case_id=case_id,
        entity_type="case",
        entity_id=case_id,
        details={
            "question": payload.question[:500],
            "evidence_ids": payload.evidence_ids,
            "sources": len(events),
        },
    )
    db.commit()
    return ChatOut(
        answer=answer,
        model=settings.chat_model,
        provenance="pretrained:Qwen/Qwen2.5-0.5B-Instruct@apache-2.0",
        sources=[
            {
                "evidence_id": item.get("evidence_id"),
                "filename": item.get("filename"),
                "sha256": item.get("sha256"),
                "module": item.get("module"),
            }
            for item in events[:30]
        ],
        disclaimer=DISCLAIMER,
        latency_ms=latency_ms,
    )


@router.get("/cases/{case_id}/timeline", response_model=TimelineOut)
def case_timeline(
    case_id: int,
    evidence_ids: list[int] | None = Query(default=None),
    db: Session = Depends(get_db),
    _user: User = Depends(require_examiner),
) -> TimelineOut:
    if db.get(Case, case_id) is None:
        raise HTTPException(status_code=404, detail="Case not found")
    events = _case_context(db, case_id, evidence_ids)
    events.sort(
        key=lambda item: (
            str(_event_time(item)),
            float(item["offset_s"])
            if isinstance(item.get("offset_s"), (int, float))
            else 0.0,
        )
    )
    formatted: list[TimelineEventOut] = []
    for item in events:
        formatted.append(
            TimelineEventOut(
                timestamp=str(_event_time(item)),
                evidence_id=int(item.get("evidence_id") or 0),
                filename=str(item.get("filename") or "unknown"),
                module=str(item.get("module") or "unknown"),
                label=item.get("label"),
                summary=str(item.get("summary") or "")[:600],
                sha256=str(item.get("sha256") or "unknown"),
            )
        )
    correlations: list[dict[str, Any]] = []
    for index, first in enumerate(events):
        first_offset = first.get("offset_s")
        if not isinstance(first_offset, (int, float)):
            continue
        for second in events[index + 1 :]:
            second_offset = second.get("offset_s")
            if not isinstance(second_offset, (int, float)):
                continue
            delta = abs(float(second_offset) - float(first_offset))
            if delta <= 5.0:
                correlations.append(
                    {
                        "from_evidence_id": first.get("evidence_id"),
                        "to_evidence_id": second.get("evidence_id"),
                        "delta_s": round(delta, 2),
                        "reason": "time_proximity",
                    }
                )
    return TimelineOut(
        events=formatted,
        correlations=correlations[:200],
        disclaimer=DISCLAIMER,
    )


def _analyse_frame(
    case_id: int,
    frame_data: bytes,
    camera: str,
    timestamp: str | None,
    db: Session,
    user: User,
) -> CCTVFrameOut:
    started = time.perf_counter()
    digest = hashlib.sha256(frame_data).hexdigest()
    frame = cv2.imdecode(
        np.frombuffer(frame_data, dtype=np.uint8), cv2.IMREAD_COLOR
    )
    if frame is None:
        raise HTTPException(status_code=422, detail="Frame is not a decodable image")

    # CCTV shares the same YOLO singleton as video_scan. Serialise here or two
    # replicas in one process could corrupt lazy model state.
    with worker.inference_lock("video_scan"):
        model = _yolo()
        height, width = frame.shape[:2]
        detections = [
            det
            for det in _detect(model, frame, 640, settings.yolo_conf, "cctv")
            if det["cls"] in {"person", "car", "truck", "bus", "bicycle", "motorcycle"}
        ][:40]

    counts: dict[str, int] = {}
    for det in detections:
        counts[det["cls"]] = counts.get(det["cls"], 0) + 1
    summary = ", ".join(f"{key}: {value}" for key, value in sorted(counts.items())) or "none"

    derived = Path(settings.vault_dir) / "derived" / "cctv" / str(case_id)
    derived.mkdir(parents=True, exist_ok=True)
    event = {
        "case_id": case_id,
        "camera": camera,
        "timestamp": timestamp,
        "frame_sha256": digest,
        "detections": detections,
        "summary": summary,
        "disclaimer": DISCLAIMER,
    }
    # One immutable file per frame event. Append-only JSONL is unsafe when
    # several API replicas write to the same shared vault concurrently.
    event_path = derived / f"{digest[:16]}-{int(time.time() * 1000)}.json"
    try:
        with event_path.open("x", encoding="utf-8") as sink:
            json.dump(event, sink, default=str)
    except FileExistsError:
        pass

    audit.record(
        db,
        "cctv.frame_analysed",
        user_id=user.id,
        case_id=case_id,
        entity_type="case",
        entity_id=case_id,
        details={"camera": camera, "frame_sha256": digest, "summary": summary[:300]},
    )
    db.commit()
    return CCTVFrameOut(
        case_id=case_id,
        camera=camera,
        frame_sha256=digest,
        detections=detections,
        summary=summary,
        disclaimer=DISCLAIMER,
        latency_ms=int((time.perf_counter() - started) * 1000),
    )


def _decode_frame(encoded: str) -> bytes:
    try:
        return base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(
            status_code=422, detail="Frame must be base64-encoded JPEG"
        ) from None


@router.post("/cctv/frames", response_model=CCTVFrameOut)
async def analyse_cctv_frame(
    payload: CCTVFrameIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_examiner),
) -> CCTVFrameOut:
    if db.get(Case, payload.case_id) is None:
        raise HTTPException(status_code=404, detail="Case not found")
    frame_data = _decode_frame(payload.frame)
    # Inference runs off the event loop so other requests stay responsive.
    return await run_in_threadpool(
        _analyse_frame,
        payload.case_id,
        frame_data,
        payload.camera,
        payload.timestamp,
        db,
        user,
    )


@router.post("/cctv/batches", response_model=CCTVFrameBatchOut)
async def analyse_cctv_batch(
    payload: CCTVFrameBatchIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_examiner),
) -> CCTVFrameBatchOut:
    """Bounded fast-batch CCTV analysis, not continuous camera capture."""
    if db.get(Case, payload.case_id) is None:
        raise HTTPException(status_code=404, detail="Case not found")
    started = time.perf_counter()
    results: list[CCTVFrameOut] = []
    for encoded in payload.frames:
        frame_data = _decode_frame(encoded)
        results.append(
            await run_in_threadpool(
                _analyse_frame,
                payload.case_id,
                frame_data,
                payload.camera,
                payload.timestamp,
                db,
                user,
            )
        )
    return CCTVFrameBatchOut(
        case_id=payload.case_id,
        camera=payload.camera,
        frames=results,
        disclaimer=DISCLAIMER,
        total_latency_ms=int((time.perf_counter() - started) * 1000),
    )


def _websocket_user(token: str | None) -> User | None:
    if not token:
        return None
    try:
        user_id = int(decode_access_token(token).get("sub", ""))
    except Exception:  # noqa: BLE001 - invalid tokens simply reject the socket
        return None
    with SessionLocal() as db:
        user = db.get(User, user_id)
        return user if user is not None and user.is_active else None


@router.websocket("/ws/cctv/{case_id}")
async def cctv_stream(websocket: WebSocket, case_id: int) -> None:
    """Frame-oriented CCTV stream. Send JSON frames; receive detections."""
    user = _websocket_user(websocket.query_params.get("token"))
    with SessionLocal() as db:
        case_ok = db.get(Case, case_id) is not None
    if user is None or user.role not in ("EXAMINER", "ADMIN") or not case_ok:
        await websocket.close(code=1008)
        return

    await websocket.accept()
    detected = 0
    try:
        while detected < settings.cctv_max_frames_per_batch * 100:
            message = await websocket.receive_json()
            encoded = message.get("frame")
            if not isinstance(encoded, str):
                await websocket.send_json({"error": "frame must be base64 text"})
                continue
            try:
                frame_data = base64.b64decode(encoded, validate=True)
            except (binascii.Error, ValueError):
                await websocket.send_json({"error": "invalid base64 frame"})
                continue
            with SessionLocal() as db:
                out = await run_in_threadpool(
                    _analyse_frame,
                    case_id,
                    frame_data,
                    str(message.get("camera") or "camera-01")[:80],
                    message.get("timestamp"),
                    db,
                    db.merge(user),
                )
            await websocket.send_json(out.model_dump())
            detected += 1
    except WebSocketDisconnect:
        return
