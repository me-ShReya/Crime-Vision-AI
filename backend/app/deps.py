"""Request dependencies: database session, bearer auth, role gates."""

from __future__ import annotations

from collections.abc import Iterator

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .db import SessionLocal
from .models import User
from .security import decode_access_token

bearer = HTTPBearer(auto_error=False)

UNAUTHORISED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Not authenticated",
    headers={"WWW-Authenticate": "Bearer"},
)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise UNAUTHORISED
    try:
        payload = decode_access_token(credentials.credentials)
        user_id = int(payload.get("sub", ""))
    except (jwt.PyJWTError, ValueError):
        raise UNAUTHORISED from None

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise UNAUTHORISED
    return user


def require_examiner(user: User = Depends(get_current_user)) -> User:
    """Both roles may analyse; ADMIN exists for user management only."""
    if user.role not in ("EXAMINER", "ADMIN"):
        raise HTTPException(status_code=403, detail="Examiner role required")
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "ADMIN":
        raise HTTPException(status_code=403, detail="Admin role required")
    return user
