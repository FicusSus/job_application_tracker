import uuid
from datetime import datetime

from app.schemas.common import InputModel, OptionalStr255, ORMModel


class UserRead(ORMModel):
    id: uuid.UUID
    email: str
    full_name: str | None
    is_active: bool
    created_at: datetime


class UserUpdate(InputModel):
    full_name: OptionalStr255 = None
