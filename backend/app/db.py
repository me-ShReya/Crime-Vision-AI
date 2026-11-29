"""Database engine, session factory, and schema bootstrap.

SQLite is the system of record. WAL mode is enabled on every connection so the
API can read while the single inference worker writes. Foreign keys are enforced
because the audit trail depends on them.
"""

from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings


class Base(DeclarativeBase):
    pass


def _build_engine(db_path: str):
    engine = create_engine(
        f"sqlite+pysqlite:///{db_path}",
        connect_args={"check_same_thread": False, "timeout": 15},
        pool_pre_ping=True,
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _set_pragmas(dbapi_connection, _record) -> None:  # noqa: ANN001
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=15000")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.close()

    return engine


engine = _build_engine(str(settings.db_path))

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    expire_on_commit=False,
    class_=Session,
)

# Append-only audit trail and immutable originals are enforced by the storage
# layer, not only by the API. These are idempotent so startup can run them
# unconditionally.
_TRIGGERS = (
    """
    CREATE TRIGGER IF NOT EXISTS audit_no_update
    BEFORE UPDATE ON audit_logs
    BEGIN
        SELECT RAISE(ABORT, 'audit_logs is append-only');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS audit_no_delete
    BEFORE DELETE ON audit_logs
    BEGIN
        SELECT RAISE(ABORT, 'audit_logs is append-only');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS evidence_hash_immutable
    BEFORE UPDATE OF sha256_hash, stored_path ON evidence
    BEGIN
        SELECT RAISE(ABORT, 'evidence originals are immutable');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS evidence_no_delete
    BEFORE DELETE ON evidence
    BEGIN
        SELECT RAISE(ABORT, 'evidence rows cannot be deleted');
    END
    """,
)


def init_db() -> None:
    from . import models  # noqa: F401  (register mappers before create_all)

    Base.metadata.create_all(bind=engine)
    with engine.begin() as connection:
        for statement in _TRIGGERS:
            connection.execute(text(statement))


def get_session() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
