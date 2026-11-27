import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

import jwt
from pwdlib import PasswordHash

from app.core.config import get_settings
from app.core.exceptions import AuthenticationError

TokenType = Literal["access", "refresh"]

_password_hash = PasswordHash.recommended()
_DUMMY_HASH = _password_hash.hash(secrets.token_urlsafe(16))


@dataclass(frozen=True, slots=True)
class TokenPayload:
    user_id: uuid.UUID
    session_id: uuid.UUID
    jti: str
    token_type: TokenType
    expires_at: datetime


def hash_password(password: str) -> str:
    return _password_hash.hash(password)


def verify_password(password: str, hashed_password: str | None) -> bool:
    """Verifies a password; runs a dummy check when no hash exists to keep timing uniform."""
    if hashed_password is None:
        _password_hash.verify(password, _DUMMY_HASH)
        return False
    return _password_hash.verify(password, hashed_password)


def hash_token_id(jti: str) -> str:
    return hashlib.sha256(jti.encode()).hexdigest()


def new_token_id() -> str:
    return secrets.token_urlsafe(32)


def utcnow() -> datetime:
    return datetime.now(UTC)


def _encode(
    *,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    token_type: TokenType,
    jti: str,
    expires_at: datetime,
) -> str:
    settings = get_settings()
    payload = {
        "sub": str(user_id),
        "sid": str(session_id),
        "type": token_type,
        "jti": jti,
        "iat": utcnow(),
        "exp": expires_at,
    }
    return jwt.encode(
        payload, settings.jwt_secret_key.get_secret_value(), algorithm=settings.jwt_algorithm
    )


def create_access_token(user_id: uuid.UUID, session_id: uuid.UUID) -> tuple[str, int]:
    settings = get_settings()
    lifetime = timedelta(minutes=settings.access_token_expire_minutes)
    token = _encode(
        user_id=user_id,
        session_id=session_id,
        token_type="access",
        jti=new_token_id(),
        expires_at=utcnow() + lifetime,
    )
    return token, int(lifetime.total_seconds())


def create_refresh_token(
    user_id: uuid.UUID, session_id: uuid.UUID, jti: str, expires_at: datetime
) -> str:
    return _encode(
        user_id=user_id,
        session_id=session_id,
        token_type="refresh",
        jti=jti,
        expires_at=expires_at,
    )


def decode_token(token: str, expected_type: TokenType) -> TokenPayload:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key.get_secret_value(),
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "sid", "type", "jti", "exp", "iat"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Token has expired") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthenticationError("Invalid token") from exc

    if payload.get("type") != expected_type:
        raise AuthenticationError("Invalid token type")

    try:
        return TokenPayload(
            user_id=uuid.UUID(payload["sub"]),
            session_id=uuid.UUID(payload["sid"]),
            jti=str(payload["jti"]),
            token_type=expected_type,
            expires_at=datetime.fromtimestamp(payload["exp"], tz=UTC),
        )
    except (ValueError, TypeError) as exc:
        raise AuthenticationError("Invalid token") from exc
