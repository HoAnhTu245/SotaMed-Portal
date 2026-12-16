"""Authentication routes: /api/v1/auth/login, /api/v1/auth/logout, /api/v1/me."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from src.auth.deps import CurrentUser, audit
from src.auth.models import AuditResult, User
from src.auth.schemas import LoginRequest, TokenResponse, UserOut
from src.auth.security import DUMMY_PASSWORD_HASH, create_access_token, verify_password
from src.db import get_db

router = APIRouter(prefix="/api/v1", tags=["auth"])


@router.post("/auth/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    db: Annotated[Session, Depends(get_db)],
) -> TokenResponse:
    """Authenticate username/password and return an HS256 JWT."""
    user = db.scalar(
        select(User).options(joinedload(User.role)).where(User.username == payload.username)
    )
    target_hash = user.password_hash if user is not None else DUMMY_PASSWORD_HASH
    password_ok = verify_password(payload.password, target_hash)

    if user is None or not user.is_active or not password_ok:
        audit(
            db,
            user_id=user.id if user is not None else None,
            action="LOGIN",
            result=AuditResult.FAIL.value,
            detail="reason=invalid_credentials",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    role_code = user.role.code if user.role else ""
    token = create_access_token(
        user_id=user.id,
        username=user.username,
        role=role_code,
        token_version=user.token_version,
    )
    audit(
        db,
        user_id=user.id,
        action="LOGIN",
        result=AuditResult.SUCCESS.value,
        detail=f"role={role_code}",
    )
    return TokenResponse(access_token=token)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    user: CurrentUser,
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    """Invalidate all existing JWTs for the current user by incrementing token_version."""
    user.token_version += 1
    db.add(user)
    db.commit()
    audit(
        db,
        user_id=user.id,
        action="LOGOUT",
        result=AuditResult.SUCCESS.value,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _to_user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        username=user.username,
        full_name=user.full_name,
        role=user.role.code if user.role else "",
        practitioner_id=user.practitioner_id,
        is_active=user.is_active,
    )


@router.get("/me", response_model=UserOut)
def get_me(user: CurrentUser) -> UserOut:
    """Return current authenticated user profile."""
    return _to_user_out(user)


@router.get("/auth/me", response_model=UserOut)
def get_auth_me(user: CurrentUser) -> UserOut:
    """Alias for /api/v1/me returning current authenticated user profile."""
    return _to_user_out(user)
