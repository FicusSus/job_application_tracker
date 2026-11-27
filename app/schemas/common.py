import math
from typing import Annotated, Any

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    PlainSerializer,
    StringConstraints,
)


class InputModel(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


def _url_to_str(value: HttpUrl) -> str:
    url = str(value)
    if len(url) > 2048:
        raise ValueError("URL must be at most 2048 characters long")
    return url


UrlStr = Annotated[HttpUrl, AfterValidator(_url_to_str), PlainSerializer(str, return_type=str)]
NonEmptyStr255 = Annotated[str, StringConstraints(min_length=1, max_length=255)]
OptionalStr255 = Annotated[str, StringConstraints(max_length=255)] | None


class Page[T](BaseModel):
    items: list[T]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    size: int = Field(ge=1)
    pages: int = Field(ge=0)

    @classmethod
    def build(cls, items: list[Any], total: int, page: int, size: int) -> "Page[T]":
        return cls(items=items, total=total, page=page, size=size, pages=math.ceil(total / size))


class ErrorDetail(BaseModel):
    field: str
    message: str
    type: str


class ErrorBody(BaseModel):
    code: str
    message: str
    details: list[ErrorDetail] | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


def error_responses(*status_codes: int) -> dict[int | str, dict[str, Any]]:
    descriptions = {
        401: "Missing, invalid or expired access token",
        403: "Forbidden",
        404: "Resource not found",
        409: "Conflict with existing data",
        422: "Validation error",
    }
    return {
        code: {"model": ErrorResponse, "description": descriptions.get(code, "Error")}
        for code in status_codes
    }
