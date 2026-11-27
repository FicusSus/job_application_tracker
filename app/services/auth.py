import uuid
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import AuthenticationError, ConflictError, PermissionDeniedError
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    hash_token_id,
    new_token_id,
    utcnow,
    verify_password,
)
from app.models import User, UserSession
from app.schemas.auth import RegisterRequest, TokenResponse


class AuthService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def register(self, data: RegisterRequest) -> User:
        if await self._get_user_by_email(data.email) is not None:
            raise ConflictError("A user with this email already exists")

        user = User(
            email=data.email,
            hashed_password=hash_password(data.password),
            full_name=data.full_name,
        )
        self.session.add(user)
        try:
            await self.session.commit()
        except IntegrityError as exc:
            await self.session.rollback()
            raise ConflictError("A user with this email already exists") from exc
        return user

    async def login(self, email: str, password: str) -> TokenResponse:
        user = await self._get_user_by_email(email)
        password_ok = verify_password(password, user.hashed_password if user else None)
        if user is None or not password_ok:
            raise AuthenticationError("Incorrect email or password")
        if not user.is_active:
            raise PermissionDeniedError("User account is disabled")

        session_id = uuid.uuid4()
        jti = new_token_id()
        expires_at = utcnow() + timedelta(days=get_settings().refresh_token_expire_days)
        self.session.add(
            UserSession(
                id=session_id,
                user_id=user.id,
                refresh_token_hash=hash_token_id(jti),
                expires_at=expires_at,
            )
        )
        await self.session.commit()
        return self._issue_tokens(user.id, session_id, jti, expires_at)

    async def refresh(self, refresh_token: str) -> TokenResponse:
        payload = decode_token(refresh_token, expected_type="refresh")
        user_session = await self.session.scalar(
            select(UserSession)
            .where(UserSession.id == payload.session_id, UserSession.user_id == payload.user_id)
            .with_for_update()
        )
        now = utcnow()
        if user_session is None or user_session.is_revoked or user_session.expires_at <= now:
            raise AuthenticationError("Session is no longer valid")

        if user_session.refresh_token_hash != hash_token_id(payload.jti):
            # A rotated-out refresh token was presented again: treat the session as compromised.
            user_session.revoked_at = now
            await self.session.commit()
            raise AuthenticationError("Refresh token has already been used")

        user = await self.session.get(User, user_session.user_id)
        if user is None or not user.is_active:
            raise AuthenticationError("Session is no longer valid")

        jti = new_token_id()
        user_session.refresh_token_hash = hash_token_id(jti)
        user_session.expires_at = now + timedelta(days=get_settings().refresh_token_expire_days)
        user_session.last_used_at = now
        await self.session.commit()
        return self._issue_tokens(user.id, user_session.id, jti, user_session.expires_at)

    async def logout(self, session_id: uuid.UUID) -> None:
        await self.session.execute(
            update(UserSession)
            .where(UserSession.id == session_id, UserSession.revoked_at.is_(None))
            .values(revoked_at=utcnow())
        )
        await self.session.commit()

    async def logout_all(self, user_id: uuid.UUID) -> None:
        await self.session.execute(
            update(UserSession)
            .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
            .values(revoked_at=utcnow())
        )
        await self.session.commit()

    async def _get_user_by_email(self, email: str) -> User | None:
        return await self.session.scalar(select(User).where(User.email == email.lower()))

    @staticmethod
    def _issue_tokens(
        user_id: uuid.UUID, session_id: uuid.UUID, jti: str, refresh_expires_at: datetime
    ) -> TokenResponse:
        access_token, expires_in = create_access_token(user_id, session_id)
        return TokenResponse(
            access_token=access_token,
            refresh_token=create_refresh_token(user_id, session_id, jti, refresh_expires_at),
            expires_in=expires_in,
        )
