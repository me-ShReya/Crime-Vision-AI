"""Evidence vault paths, content sniffing, and safe writes.

Rule zero: never trust a client-supplied path or extension. Files are stored
under their own SHA-256, the extension is derived from a MIME allowlist, and
every artifact read is resolved back inside the vault root before it is opened.
"""

from __future__ import annotations

import os
import re
import shutil
import stat
from pathlib import Path

from .config import settings

# Declared MIME -> canonical extension. This is the allowlist; anything not in
# here is rejected before a byte is written.
EXT_BY_MIME: dict[str, str] = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "video/mp4": ".mp4",
    "video/quicktime": ".mov",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/mpeg": ".mp3",
    "audio/mp4": ".m4a",
    "audio/ogg": ".ogg",
    "text/csv": ".csv",
    "application/vnd.ms-excel": ".csv",
    "text/plain": ".txt",
}

FAMILY: dict[str, str] = {
    "image/jpeg": "image",
    "image/png": "image",
    "image/webp": "image",
    "video/mp4": "video",
    "video/quicktime": "video",
    "audio/wav": "audio",
    "audio/x-wav": "audio",
    "audio/mpeg": "audio",
    "audio/mp4": "audio",
    "audio/ogg": "audio",
    "text/csv": "text",
    "application/vnd.ms-excel": "text",
    "text/plain": "text",
}

MODALITY_BY_FAMILY: dict[str, str] = {
    "image": "IMAGE",
    "video": "VIDEO",
    "audio": "AUDIO",
    # Tabular genetic data stays DNA; free-form pasted notes are documents.
    "text": "DNA",
}

_SAFE_ARTIFACT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")


def _detect_mime(head: bytes) -> str | None:
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "audio/x-wav"
    if head[4:8] == b"ftyp":
        brand = head[8:12]
        return "video/quicktime" if brand == b"qt  " else "video/mp4"
    if head.startswith(b"ID3") or head[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return "audio/mpeg"
    # WhatsApp push-to-talk arrives as Ogg/Opus. Verify the codec identifier so
    # an unrelated Ogg container is not silently accepted as audio evidence.
    if head.startswith(b"OggS") and (b"OpusHead" in head[:64] or b"\x01vorbis" in head[:64]):
        return "audio/ogg"
    return None


def _looks_like_text(head: bytes) -> bool:
    if b"\x00" in head:
        return False
    try:
        head.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def resolve_mime(head: bytes, declared: str | None) -> str | None:
    """Return the canonical MIME for the file, or None to reject it.

    Content wins over the client's claim. A JPEG uploaded as ``image/png`` is
    stored as JPEG; an executable uploaded as ``image/png`` is rejected.
    """
    declared = (declared or "").split(";")[0].strip().lower()
    detected = _detect_mime(head)

    if declared in ("text/csv", "application/vnd.ms-excel"):
        return "text/csv" if _looks_like_text(head) else None

    # Plain text has no magic bytes. The declaration is honoured only when the
    # bytes decode as UTF-8 and contain no NUL, so binaries cannot masquerade as
    # pasted notes.
    if declared == "text/plain":
        return "text/plain" if _looks_like_text(head) else None

    if detected is None:
        return None

    # An MP4 container can carry audio-only content; honour an audio claim.
    if detected == "video/mp4" and declared == "audio/mp4":
        return "audio/mp4"

    if declared in EXT_BY_MIME:
        if FAMILY[declared] == FAMILY[detected]:
            return detected
        return None

    return detected


def modality_for(mime: str) -> str:
    if mime == "text/plain":
        return "DOC"
    return MODALITY_BY_FAMILY[FAMILY[mime]]


def vault_root() -> Path:
    return Path(settings.vault_dir)


def originals_dir() -> Path:
    return vault_root() / "originals"


def original_path(sha256: str, mime: str) -> Path:
    ext = EXT_BY_MIME[mime]
    return originals_dir() / sha256[:2] / f"{sha256}{ext}"


def store_original(temp_path: Path, sha256: str, mime: str) -> Path:
    """Move a hashed temp file into the vault and make it read-only."""
    target = original_path(sha256, mime)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        temp_path.unlink(missing_ok=True)
    else:
        shutil.move(str(temp_path), str(target))
    try:
        os.chmod(target, stat.S_IREAD)
    except OSError:
        pass
    return target


def artifact_dir(case_id: int, evidence_id: int) -> Path:
    path = vault_root() / "artifacts" / str(case_id) / str(evidence_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


def safe_artifact_name(name: str) -> str:
    if not _SAFE_ARTIFACT.match(name):
        raise ValueError(f"unsafe artifact name: {name!r}")
    return name


def relative_to_vault(path: Path) -> str:
    return Path(path).resolve().relative_to(vault_root().resolve()).as_posix()


def resolve_vault_path(relative: str) -> Path:
    """Resolve a stored relative path, refusing anything outside the vault."""
    root = vault_root().resolve()
    candidate = (root / relative).resolve()
    if candidate != root and root not in candidate.parents:
        raise ValueError("path escapes the evidence vault")
    return candidate
