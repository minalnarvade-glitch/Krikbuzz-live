"""Password hashing (bcrypt, UTF-8 72-byte safe) and HS256 JWT helpers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

import bcrypt
from jose import JWTError, jwt

from core.config import (
    get_access_token_expire_minutes,
    get_jwt_algorithm,
    get_secret_key,
)

BCRYPT_ROUNDS = 12


@dataclass(frozen=True)
class TokenData:
    user_id: int
    email: str
    role: str
    name: str


def _safe_encode(password: str) -> bytes:
    """Truncate password safely at the UTF-8 byte boundary to satisfy bcrypt's 72-byte limit."""
    encoded = password.encode("utf-8")
    if len(encoded) <= 72:
        return encoded
    truncated = encoded[:72]
    while truncated:
        try:
            truncated.decode("utf-8")
            break
        except UnicodeDecodeError:
            truncated = truncated[:-1]
    return truncated


def get_password_hash(password: str) -> str:
    """Hash a password using bcrypt (12 rounds, UTF-8 safe)."""
    hashed = bcrypt.hashpw(_safe_encode(password), bcrypt.gensalt(rounds=BCRYPT_ROUNDS))
    return hashed.decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    try:
        return bcrypt.checkpw(_safe_encode(plain_password), hashed_password.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(
    *,
    user_id: int,
    email: str,
    role: str,
    name: str,
    expires_delta: Optional[timedelta] = None,
) -> str:
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=get_access_token_expire_minutes())
    )
    payload = {
        "sub": str(user_id),
        "user_id": user_id,
        "email": email,
        "role": role,
        "name": name,
        "exp": expire,
    }
    return jwt.encode(payload, get_secret_key(), algorithm=get_jwt_algorithm())


def decode_access_token(token: str) -> Optional[TokenData]:
    try:
        payload = jwt.decode(
            token,
            get_secret_key(),
            algorithms=[get_jwt_algorithm()],
        )
        user_id = payload.get("user_id")
        email = payload.get("email")
        role = payload.get("role")
        name = payload.get("name")
        if not isinstance(user_id, int) or not email or not role:
            return None
        return TokenData(user_id=user_id, email=str(email), role=str(role), name=str(name or ""))
    except JWTError:
        return None
