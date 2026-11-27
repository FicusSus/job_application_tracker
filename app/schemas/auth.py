from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, EmailStr, Field, StringConstraints

from app.schemas.common import InputModel, OptionalStr255


def _normalize_email(value: str) -> str:
    return value.lower()


def _check_password_strength(value: str) -> str:
    if not any(char.isalpha() for char in value) or not any(char.isdigit() for char in value):
        raise ValueError("Password must contain at least one letter and one digit")
    return value


Email = Annotated[EmailStr, AfterValidator(_normalize_email)]
Password = Annotated[
    str,
    StringConstraints(min_length=8, max_length=128, strip_whitespace=False),
    AfterValidator(_check_password_strength),
]


class RegisterRequest(InputModel):
    email: Email
    password: Password
    full_name: OptionalStr255 = None


class LoginRequest(InputModel):
    email: Email
    password: Annotated[
        str, StringConstraints(min_length=1, max_length=128, strip_whitespace=False)
    ]


class RefreshRequest(InputModel):
    refresh_token: str = Field(min_length=1)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = Field(description="Access token lifetime in seconds")
