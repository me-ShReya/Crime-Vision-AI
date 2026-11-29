"""Auth primitives: hashing, tokens, and the 72-byte truncation rule."""

from __future__ import annotations

import pytest

from app import security


def test_password_roundtrip() -> None:
    digest = security.hash_password("correct horse battery staple")
    assert digest.startswith("$2b$")
    assert security.verify_password("correct horse battery staple", digest)
    assert not security.verify_password("wrong", digest)


def test_password_hash_is_salted() -> None:
    assert security.hash_password("same") != security.hash_password("same")


def test_verify_tolerates_garbage_hash() -> None:
    assert security.verify_password("x", "not-a-bcrypt-hash") is False


def test_long_password_is_truncated_not_rejected() -> None:
    # bcrypt ignores bytes past 72; hashing and verifying must agree on that.
    password = "a" * 200
    digest = security.hash_password(password)
    assert security.verify_password(password, digest)
    assert security.verify_password("a" * 72, digest)


def test_token_roundtrip() -> None:
    token, expires_in = security.create_access_token(42, "EXAMINER")
    assert expires_in > 0
    payload = security.decode_access_token(token)
    assert payload["sub"] == "42"
    assert payload["role"] == "EXAMINER"


def test_token_signed_with_other_secret_is_rejected() -> None:
    import jwt

    forged = jwt.encode({"sub": "1", "role": "ADMIN"}, "wrong-secret", algorithm="HS256")
    with pytest.raises(jwt.PyJWTError):
        security.decode_access_token(forged)


def test_sha256_matches_bytes(tmp_path) -> None:
    path = tmp_path / "sample.bin"
    path.write_bytes(b"crime vision")
    assert security.sha256_file(path) == security.sha256_bytes(b"crime vision")
