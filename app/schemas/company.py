import uuid
from datetime import datetime
from typing import Annotated

from pydantic import StringConstraints, model_validator

from app.schemas.common import InputModel, NonEmptyStr255, OptionalStr255, ORMModel, UrlStr

Industry = Annotated[str, StringConstraints(max_length=120)] | None
Description = Annotated[str, StringConstraints(max_length=5000)] | None


class CompanyCreate(InputModel):
    name: NonEmptyStr255
    website: UrlStr | None = None
    industry: Industry = None
    location: OptionalStr255 = None
    description: Description = None


class CompanyUpdate(InputModel):
    name: NonEmptyStr255 | None = None
    website: UrlStr | None = None
    industry: Industry = None
    location: OptionalStr255 = None
    description: Description = None

    @model_validator(mode="after")
    def _name_not_null(self) -> "CompanyUpdate":
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("name cannot be null")
        return self


class CompanyBrief(ORMModel):
    id: uuid.UUID
    name: str


class CompanyRead(ORMModel):
    id: uuid.UUID
    name: str
    website: str | None
    industry: str | None
    location: str | None
    description: str | None
    created_at: datetime
    updated_at: datetime
