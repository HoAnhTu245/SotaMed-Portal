"""Password hashing (bcrypt) and HS256 JWT utilities (PyJWT)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import bcrypt
import jwt

from src.config import get_settings

MAX_BCRYPT_PASSWORD_BYTES = 72

# Pre-computed bcrypt hash used for constant-time verification when a user is not found.
DUMMY_PASSWORD_HASH: str = bcrypt.hashpw(
    b"sotamed-timing-dummy-password", bcrypt.gensalt(rounds=10)
).decode("ascii")


def validate_password_bytes(password: str) -> bytes:
    """Encode password as UTF-8 and enforce bcrypt's 72-byte limit."""
    encoded = password.encode("utf-8")
    if len(encoded) > MAX_BCRYPT_PASSWORD_BYTES:
        raise ValueError("Password exceeds 72-byte UTF-8 bcrypt limit.")
    return encoded


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt."""
    pw_bytes = validate_password_bytes(password)
    return bcrypt.hashpw(pw_bytes, bcrypt.gensalt()).decode("ascii")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a bcrypt hash in constant time."""
    try:
        pw_bytes = validate_password_bytes(plain_password)
        hash_bytes = password_hash.encode("ascii")
        return bcrypt.checkpw(pw_bytes, hash_bytes)
    except (ValueError, TypeError):
        return False


def create_access_token(
    *,
    user_id: int,
    username: str,
    role: str,
    token_version: int,
    expires_minutes: int | None = None,
) -> str:
    """Create a signed HS256 JWT access token with token_version (`ver`) claim."""
    settings = get_settings()
    ttl_minutes = expires_minutes if expires_minutes is not None else settings.JWT_EXPIRE_MINUTES
    now = datetime.now(UTC)
    exp = now + timedelta(minutes=ttl_minutes)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "username": username,
        "role": role,
        "ver": token_version,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm="HS256")


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate an HS256 JWT access token."""
    settings = get_settings()
    return jwt.decode(
        token,
        settings.JWT_SECRET,
        algorithms=["HS256"],
        options={"require": ["sub", "exp", "ver"]},
    )
