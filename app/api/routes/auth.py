from fastapi import APIRouter, status

from app.api.deps import AuthContextDep, AuthServiceDep
from app.schemas.auth import LoginRequest, RefreshRequest, RegisterRequest, TokenResponse
from app.schemas.common import error_responses
from app.schemas.user import UserRead

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(409, 422),
    summary="Register a new user",
)
async def register(data: RegisterRequest, service: AuthServiceDep) -> UserRead:
    user = await service.register(data)
    return UserRead.model_validate(user)


@router.post(
    "/login",
    response_model=TokenResponse,
    responses=error_responses(401, 403, 422),
    summary="Log in and receive an access/refresh token pair",
)
async def login(data: LoginRequest, service: AuthServiceDep) -> TokenResponse:
    return await service.login(data.email, data.password)


@router.post(
    "/refresh",
    response_model=TokenResponse,
    responses=error_responses(401, 422),
    summary="Exchange a refresh token for a new token pair",
    description="Refresh tokens are single-use. Reusing a rotated token revokes the session.",
)
async def refresh(data: RefreshRequest, service: AuthServiceDep) -> TokenResponse:
    return await service.refresh(data.refresh_token)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(401),
    summary="Revoke the current session",
)
async def logout(context: AuthContextDep, service: AuthServiceDep) -> None:
    await service.logout(context.session_id)


@router.post(
    "/logout-all",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(401),
    summary="Revoke every session of the current user",
)
async def logout_all(context: AuthContextDep, service: AuthServiceDep) -> None:
    await service.logout_all(context.user.id)
