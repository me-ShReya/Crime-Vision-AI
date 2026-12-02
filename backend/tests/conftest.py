"""Test bootstrap.

The application builds its database engine at import time, so the environment
has to be pointed at a scratch directory *before* anything under ``app`` is
imported. That is why this module sets environment variables at module scope
rather than in a fixture.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

_SCRATCH = Path(tempfile.mkdtemp(prefix="crimevision-tests-"))

os.environ["CV_DB_PATH"] = str(_SCRATCH / "test.db")
os.environ["CV_VAULT_DIR"] = str(_SCRATCH / "vault")
os.environ["CV_WEIGHTS_DIR"] = str(_SCRATCH / "weights")
os.environ["CV_JWT_SECRET"] = "test-only-secret-at-least-32-bytes"
os.environ["CV_JWT_EXPIRY_HOURS"] = "1"
os.environ["CV_DEMO_MODE"] = "live"

import pytest  # noqa: E402

from app import worker  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.models import User  # noqa: E402
from app.security import hash_password  # noqa: E402

FIXTURES = BACKEND / "fixtures"
IMAGE_FIXTURE = FIXTURES / "media" / "gan_face.jpg"
DNA_FIXTURE = FIXTURES / "dna" / "profile_light.csv"

PASSWORD = "Test#2026"
EXAMINER_EMAIL = "examiner@test.local"
ADMIN_EMAIL = "admin@test.local"


@pytest.fixture(scope="session", autouse=True)
def _schema() -> None:
    init_db()


@pytest.fixture()
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(scope="session", autouse=True)
def _users(_schema) -> None:
    with SessionLocal() as session:
        for name, email, role in (
            ("Test Examiner", EXAMINER_EMAIL, "EXAMINER"),
            ("Test Admin", ADMIN_EMAIL, "ADMIN"),
        ):
            if session.query(User).filter(User.email == email).first() is None:
                session.add(
                    User(
                        name=name,
                        email=email,
                        password_hash=hash_password(PASSWORD),
                        role=role,
                    )
                )
        session.commit()


@pytest.fixture()
def client(monkeypatch):
    """API client with the inference queue disabled.

    Model inference is covered by ``scripts/day0_gate.py``, which is a
    deliberate, measurable gate. Unit tests must not spend minutes loading
    torch to assert a status code.
    """
    from fastapi.testclient import TestClient

    monkeypatch.setattr(worker, "enqueue", lambda job_id: None)
    monkeypatch.setattr(worker, "start", lambda: None)
    monkeypatch.setattr(worker, "stop", lambda timeout=5.0: None)

    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


def auth_headers(client, email: str = EXAMINER_EMAIL) -> dict[str, str]:
    response = client.post(
        "/api/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture()
def examiner(client):
    return auth_headers(client, EXAMINER_EMAIL)


@pytest.fixture()
def admin(client):
    return auth_headers(client, ADMIN_EMAIL)
