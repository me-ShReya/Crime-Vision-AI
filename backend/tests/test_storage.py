"""Storage layer: MIME sniffing, vault containment, artifact names.

These are the guards that stop a hostile upload from escaping the vault, so
they are tested against hostile input rather than happy paths.
"""

from __future__ import annotations

import pytest

from app import storage


def test_content_wins_over_declared_type() -> None:
    jpeg = b"\xff\xd8\xff\xe0" + b"\x00" * 64
    # A JPEG announced as PNG is stored as what it actually is.
    assert storage.resolve_mime(jpeg, "image/png") == "image/jpeg"


def test_family_mismatch_is_rejected() -> None:
    jpeg = b"\xff\xd8\xff\xe0" + b"\x00" * 64
    assert storage.resolve_mime(jpeg, "video/mp4") is None


def test_executable_is_rejected() -> None:
    assert storage.resolve_mime(b"MZ\x90\x00" + b"\x00" * 60, "image/png") is None


def test_binary_csv_is_rejected() -> None:
    assert storage.resolve_mime(b"rsID,count\n\x00\x01\x02", "text/csv") is None


def test_csv_is_accepted() -> None:
    assert storage.resolve_mime(b"rsID,allele_count\nrs1,2\n", "text/csv") == "text/csv"


def test_wav_is_recognised() -> None:
    wav = b"RIFF" + b"\x00\x00\x00\x00" + b"WAVEfmt "
    assert storage.resolve_mime(wav, "audio/wav") == "audio/x-wav"


def test_ogg_opus_is_recognised() -> None:
    """WhatsApp push-to-talk clips are Ogg/Opus and must be accepted as audio."""
    head = b"OggS" + b"\x00" * 24 + b"OpusHead" + b"\x00" * 32
    assert storage.resolve_mime(head, "audio/ogg") == "audio/ogg"
    assert storage.modality_for("audio/ogg") == "AUDIO"


def test_ogg_without_codec_id_is_rejected() -> None:
    """An arbitrary Ogg container is not silently accepted as speech evidence."""
    assert storage.resolve_mime(b"OggS" + b"\x00" * 60, "audio/ogg") is None


@pytest.mark.parametrize(
    "name",
    ["../escape.png", "sub/dir.png", ".hidden.png", "", "a" * 200],
)
def test_unsafe_artifact_names_are_refused(name: str) -> None:
    with pytest.raises(ValueError):
        storage.safe_artifact_name(name)


@pytest.mark.parametrize("name", ["ela_overlay.png", "face_0.jpg", "mask-1.png"])
def test_safe_artifact_names_pass(name: str) -> None:
    assert storage.safe_artifact_name(name) == name


def test_vault_path_escape_is_refused() -> None:
    with pytest.raises(ValueError):
        storage.resolve_vault_path("../../etc/passwd")


def test_vault_path_inside_is_resolved() -> None:
    resolved = storage.resolve_vault_path("originals/ab/abcd.jpg")
    assert resolved.name == "abcd.jpg"
    assert storage.vault_root().resolve() in resolved.parents


def test_modality_mapping() -> None:
    assert storage.modality_for("image/jpeg") == "IMAGE"
    assert storage.modality_for("video/mp4") == "VIDEO"
    assert storage.modality_for("audio/wav") == "AUDIO"
    assert storage.modality_for("text/csv") == "DNA"
