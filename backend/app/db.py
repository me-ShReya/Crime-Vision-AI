"""Database engine, session factory, and schema bootstrap.

SQLite is the local-development system of record; Postgres is the supported
multi-instance backend. Both enforce the same custody invariants: audit rows
are append-only and evidence originals cannot be changed or deleted.

WAL mode and PRAGMAs are applied to every SQLite connection. Postgres uses its
own MVCC, so the worker can claim jobs with ``FOR UPDATE SKIP LOCKED`` without
blocking API readers or other workers.
"""

from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings


class Base(DeclarativeBase):
    pass


def _database_url() -> tuple[str, bool]:
    configured = (settings.database_url or "").strip()
    if configured:
        if configured.startswith("postgresql://"):
            configured = configured.replace("postgresql://", "postgresql+psycopg://", 1)
        return configured, configured.startswith("postgresql+psycopg://")
    return f"sqlite+pysqlite:///{settings.db_path}", False


def _build_engine(url: str, postgres: bool) -> Engine:
    if postgres:
        return create_engine(
            url,
            pool_pre_ping=True,
            pool_size=10,
            max_overflow=20,
            future=True,
        )

    engine = create_engine(
        url,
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


_DATABASE_URL, _IS_POSTGRES = _database_url()
engine = _build_engine(_DATABASE_URL, _IS_POSTGRES)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    expire_on_commit=False,
    class_=Session,
)

_SQLITE_TRIGGERS = (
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

_POSTGRES_TRIGGERS = (
    """
    CREATE OR REPLACE FUNCTION cv_reject_audit_change() RETURNS trigger AS $$
    BEGIN
        RAISE EXCEPTION 'audit_logs is append-only';
    END;
    $$ LANGUAGE plpgsql
    """,
    """
    CREATE OR REPLACE FUNCTION cv_reject_evidence_change() RETURNS trigger AS $$
    BEGIN
        IF NEW.sha256_hash IS DISTINCT FROM OLD.sha256_hash
           OR NEW.stored_path IS DISTINCT FROM OLD.stored_path THEN
            RAISE EXCEPTION 'evidence originals are immutable';
        END IF;
        RETURN NEW;
    END;
    $$ LANGUAGE plpgsql
    """,
    """
    CREATE OR REPLACE FUNCTION cv_reject_delete() RETURNS trigger AS $$
    BEGIN
        RAISE EXCEPTION 'custody rows cannot be deleted';
    END;
    $$ LANGUAGE plpgsql
    """,
    "DROP TRIGGER IF EXISTS audit_no_update ON audit_logs",
    "DROP TRIGGER IF EXISTS audit_no_delete ON audit_logs",
    "DROP TRIGGER IF EXISTS evidence_hash_immutable ON evidence",
    "DROP TRIGGER IF EXISTS evidence_no_delete ON evidence",
    """
    CREATE TRIGGER audit_no_update
    BEFORE UPDATE ON audit_logs
    FOR EACH ROW EXECUTE FUNCTION cv_reject_audit_change()
    """,
    """
    CREATE TRIGGER audit_no_delete
    BEFORE DELETE ON audit_logs
    FOR EACH ROW EXECUTE FUNCTION cv_reject_delete()
    """,
    """
    CREATE TRIGGER evidence_hash_immutable
    BEFORE UPDATE ON evidence
    FOR EACH ROW EXECUTE FUNCTION cv_reject_evidence_change()
    """,
    """
    CREATE TRIGGER evidence_no_delete
    BEFORE DELETE ON evidence
    FOR EACH ROW EXECUTE FUNCTION cv_reject_delete()
    """,
)


# Fixed application-level key so every process serialises schema bootstrap.
# Compose starts init, api, and stream together; without this lock their
# CREATE OR REPLACE FUNCTION calls can collide with "tuple concurrently
# updated", even though each statement is individually idempotent.
_BOOTSTRAP_LOCK_KEY = 7247947769701


def init_db() -> None:
    from . import models  # noqa: F401  (register mappers before create_all)

    statements = _POSTGRES_TRIGGERS if _IS_POSTGRES else _SQLITE_TRIGGERS
    if _IS_POSTGRES:
        # Keep create_all and the trigger DDL in the same transaction as the
        # advisory lock. Advisory xact locks are released on commit, so a
        # second replica waits here instead of racing the first one.
        with engine.begin() as connection:
            connection.execute(
                text("SELECT pg_advisory_xact_lock(:lock_key)"),
                {"lock_key": _BOOTSTRAP_LOCK_KEY},
            )
            Base.metadata.create_all(bind=connection)
            for statement in statements:
                connection.execute(text(statement))
        return

    Base.metadata.create_all(bind=engine)
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement))


def is_postgres() -> bool:
    return _IS_POSTGRES


def database_label() -> str:
    return "postgresql" if _IS_POSTGRES else "sqlite"


def get_session() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
