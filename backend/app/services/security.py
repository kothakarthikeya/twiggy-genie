"""Password hashing, JWT bearer-token auth, and user ownership helpers.

Note for beginners:
- `create_access_token()` signs a JWT containing the authenticated user's UUID
  in the `sub` claim.
- `decode_access_token()` cryptographically verifies the signature, issuer,
  and expiry timestamp before returning the user's UUID.
- MCP requests strictly require `Authorization: Bearer <token>`.
- Commerce API endpoints accept `Authorization: Bearer <token>` and still
  support `X-User-Id` for backward compatibility with Stage 3 tests.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID

import jwt
from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.user import User

PBKDF2_ITERATIONS = 100_000


def hash_password(password: str) -> str:
    """Hash a plaintext password using PBKDF2-HMAC-SHA256 with a random salt."""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        PBKDF2_ITERATIONS,
    ).hex()
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2 hash."""
    try:
        algorithm, iterations_str, salt, expected_digest = stored_hash.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        iterations = int(iterations_str)
    except ValueError:
        return False

    actual_digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        iterations,
    ).hex()
    return hmac.compare_digest(actual_digest, expected_digest)


def create_access_token(
    user_id: UUID,
    ttl_minutes: int | None = None,
) -> tuple[str, int]:
    """Create a signed HS256 JWT bearer token for the given user ID.

    Returns `(token, expires_at_unix_timestamp)`.
    """
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(
        minutes=ttl_minutes if ttl_minutes is not None else settings.jwt_token_ttl_minutes
    )
    payload = {
        "sub": str(user_id),
        "iss": settings.jwt_issuer,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return token, int(expires_at.timestamp())


def decode_access_token(token: str) -> tuple[UUID, dict]:
    """Verify and decode a JWT bearer token.

    Raises `ValueError` if the token is malformed, expired, wrong issuer,
    or has an invalid signature / subject claim.
    """
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            issuer=settings.jwt_issuer,
            options={"require": ["sub", "exp", "iat", "iss"]},
        )
    except jwt.PyJWTError as exc:
        raise ValueError(f"Invalid or expired bearer token: {exc}") from exc

    sub = claims.get("sub")
    if not isinstance(sub, str):
        raise ValueError("Token subject ('sub') is missing or invalid.")

    try:
        user_uuid = UUID(sub)
    except ValueError as exc:
        raise ValueError("Token subject ('sub') is not a valid UUID.") from exc

    return user_uuid, claims


def get_current_user(
    authorization: str | None = Header(default=None, alias="Authorization"),
    x_user_id: str | None = Header(default=None, alias="X-User-Id"),
    db: Session = Depends(get_db),
) -> User:
    """Resolve the current user from `Authorization: Bearer <token>` or `X-User-Id`."""
    user_uuid: UUID | None = None

    if authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid Authorization header. Expected 'Bearer <token>'.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        try:
            user_uuid, _claims = decode_access_token(token.strip())
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=str(exc),
                headers={"WWW-Authenticate": "Bearer"},
            ) from exc
    elif x_user_id and settings.allow_header_user_id_auth and not settings.is_production:
        try:
            user_uuid = UUID(x_user_id)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid X-User-Id header format. Expected a UUID.",
            ) from exc
    else:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or unsupported authentication. Provide Authorization: Bearer <token>.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = db.get(User, user_uuid)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def ensure_owner(current_user: User, owner_user_id: UUID, resource_name: str) -> None:
    """Reject cross-user access with HTTP 403 Forbidden."""
    if current_user.id != owner_user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"You are not allowed to access another user's {resource_name}.",
        )
