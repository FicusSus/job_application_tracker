import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AuthenticationError, PermissionDeniedError
from app.core.security import decode_token
from app.db.session import get_session
from app.models import User, UserSession
from app.services.applications import ApplicationService
from app.services.auth import AuthService
from app.services.companies import CompanyService
from app.services.stats import StatsService

bearer_scheme = HTTPBearer(
    auto_error=False,
    description="Access token returned by `POST /api/v1/auth/login`.",
)

SessionDep = Annotated[AsyncSession, Depends(get_session)]


@dataclass(frozen=True, slots=True)
class AuthContext:
    user: User
    session_id: uuid.UUID


async def get_auth_context(
    session: SessionDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> AuthContext:
    if credentials is None:
        raise AuthenticationError("Not authenticated")

    payload = decode_token(credentials.credentials, expected_type="access")
    user = await session.scalar(
        select(User)
        .join(UserSession, UserSession.user_id == User.id)
        .where(
            User.id == payload.user_id,
            UserSession.id == payload.session_id,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > func.now(),
        )
    )
    if user is None:
        raise AuthenticationError("Session is no longer valid")
    if not user.is_active:
        raise PermissionDeniedError("User account is disabled")
    return AuthContext(user=user, session_id=payload.session_id)


AuthContextDep = Annotated[AuthContext, Depends(get_auth_context)]


async def get_current_user(context: AuthContextDep) -> User:
    return context.user


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_auth_service(session: SessionDep) -> AuthService:
    return AuthService(session)


def get_company_service(session: SessionDep, user: CurrentUser) -> CompanyService:
    return CompanyService(session, user.id)


def get_application_service(session: SessionDep, user: CurrentUser) -> ApplicationService:
    return ApplicationService(session, user.id)


def get_stats_service(session: SessionDep, user: CurrentUser) -> StatsService:
    return StatsService(session, user.id)


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
CompanyServiceDep = Annotated[CompanyService, Depends(get_company_service)]
ApplicationServiceDep = Annotated[ApplicationService, Depends(get_application_service)]
StatsServiceDep = Annotated[StatsService, Depends(get_stats_service)]
