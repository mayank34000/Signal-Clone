import os
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError


_password_hasher = PasswordHasher()
JWT_ALGORITHM = "HS256"
DEFAULT_ACCESS_TOKEN_EXPIRE_MINUTES = 30


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    if not isinstance(plain_password, str) or not isinstance(hashed_password, str):
        return False

    try:
        return _password_hasher.verify(hashed_password, plain_password)
    except (InvalidHashError, VerificationError):
        return False


def _get_jwt_secret_key() -> str:
    secret_key = os.getenv("JWT_SECRET_KEY")
    if not secret_key:
        raise RuntimeError("JWT_SECRET_KEY environment variable must be set")
    if len(secret_key.encode("utf-8")) < 32:
        raise RuntimeError("JWT_SECRET_KEY must be at least 32 bytes when UTF-8 encoded")
    return secret_key


def _get_access_token_expiration() -> timedelta:
    value = os.getenv(
        "JWT_ACCESS_TOKEN_EXPIRE_MINUTES",
        str(DEFAULT_ACCESS_TOKEN_EXPIRE_MINUTES),
    )
    try:
        minutes = int(value)
    except ValueError as error:
        raise RuntimeError("JWT_ACCESS_TOKEN_EXPIRE_MINUTES must be an integer") from error

    if minutes <= 0:
        raise RuntimeError("JWT_ACCESS_TOKEN_EXPIRE_MINUTES must be positive")
    return timedelta(minutes=minutes)


def validate_auth_configuration() -> None:
    """Fail before auth routes mutate data if JWT settings are unusable."""
    _get_jwt_secret_key()
    _get_access_token_expiration()


def create_access_token(
    subject: str,
    expires_delta: timedelta | None = None,
) -> str:
    if expires_delta is not None and expires_delta <= timedelta(0):
        raise ValueError("expires_delta must be greater than zero")

    expires_at = datetime.now(timezone.utc) + (
        _get_access_token_expiration() if expires_delta is None else expires_delta
    )
    payload = {"sub": str(subject), "exp": expires_at}
    return jwt.encode(payload, _get_jwt_secret_key(), algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any]:
    return jwt.decode(
        token,
        _get_jwt_secret_key(),
        algorithms=[JWT_ALGORITHM],
    )
