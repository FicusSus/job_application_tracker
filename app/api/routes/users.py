from fastapi import APIRouter

from app.api.deps import CurrentUser, SessionDep
from app.schemas.common import error_responses
from app.schemas.user import UserRead, UserUpdate

router = APIRouter(prefix="/users", tags=["Users"], responses=error_responses(401))


@router.get("/me", response_model=UserRead, summary="Get the current user")
async def read_me(user: CurrentUser) -> UserRead:
    return UserRead.model_validate(user)


@router.patch(
    "/me",
    response_model=UserRead,
    responses=error_responses(422),
    summary="Update the current user's profile",
)
async def update_me(data: UserUpdate, user: CurrentUser, session: SessionDep) -> UserRead:
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(user, field, value)
    await session.commit()
    return UserRead.model_validate(user)
