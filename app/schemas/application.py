import uuid
from dataclasses import dataclass
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, Field, StringConstraints, model_validator

from app.models.application import ApplicationStatus
from app.schemas.common import InputModel, NonEmptyStr255, OptionalStr255, ORMModel, UrlStr
from app.schemas.company import CompanyBrief

JobDescription = Annotated[str, StringConstraints(max_length=20_000)] | None
Salary = Annotated[int, Field(ge=0, le=100_000_000)] | None
Currency = (
    Annotated[str, StringConstraints(pattern=r"^[A-Za-z]{3}$"), AfterValidator(str.upper)] | None
)
NoteContent = Annotated[str, StringConstraints(min_length=1, max_length=5000)]

ApplicationSortField = Literal[
    "application_date", "created_at", "updated_at", "position", "company"
]
SortOrder = Literal["asc", "desc"]


def _check_salary_range(salary_min: int | None, salary_max: int | None) -> None:
    if salary_min is not None and salary_max is not None and salary_min > salary_max:
        raise ValueError("salary_min must be less than or equal to salary_max")


class ApplicationCreate(InputModel):
    company_id: uuid.UUID | None = Field(
        default=None, description="Existing company. Mutually exclusive with company_name."
    )
    company_name: NonEmptyStr255 | None = Field(
        default=None,
        description="Company name; an existing company with the same name is reused.",
    )
    position: NonEmptyStr255
    job_description: JobDescription = None
    application_date: date | None = Field(
        default=None,
        description="Defaults to today when the status is anything other than wishlist.",
    )
    status: ApplicationStatus = ApplicationStatus.APPLIED
    salary_min: Salary = None
    salary_max: Salary = None
    salary_currency: Currency = None
    job_url: UrlStr | None = None
    location: OptionalStr255 = None

    @model_validator(mode="after")
    def _validate(self) -> "ApplicationCreate":
        if (self.company_id is None) == (self.company_name is None):
            raise ValueError("Provide exactly one of company_id or company_name")
        _check_salary_range(self.salary_min, self.salary_max)
        return self


class ApplicationUpdate(InputModel):
    company_id: uuid.UUID | None = None
    company_name: NonEmptyStr255 | None = None
    position: NonEmptyStr255 | None = None
    job_description: JobDescription = None
    application_date: date | None = None
    status: ApplicationStatus | None = None
    salary_min: Salary = None
    salary_max: Salary = None
    salary_currency: Currency = None
    job_url: UrlStr | None = None
    location: OptionalStr255 = None

    @model_validator(mode="after")
    def _validate(self) -> "ApplicationUpdate":
        if self.company_id is not None and self.company_name is not None:
            raise ValueError("Provide at most one of company_id or company_name")
        for field in ("company_id", "company_name", "position", "status"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        _check_salary_range(self.salary_min, self.salary_max)
        return self


class NoteCreate(InputModel):
    content: NoteContent


class NoteUpdate(InputModel):
    content: NoteContent


class NoteRead(ORMModel):
    id: uuid.UUID
    content: str
    created_at: datetime
    updated_at: datetime


class StatusChangeRead(ORMModel):
    id: uuid.UUID
    from_status: ApplicationStatus | None
    to_status: ApplicationStatus
    changed_at: datetime


class ApplicationRead(ORMModel):
    id: uuid.UUID
    company: CompanyBrief
    position: str
    job_description: str | None
    application_date: date | None
    status: ApplicationStatus
    salary_min: int | None
    salary_max: int | None
    salary_currency: str | None
    job_url: str | None
    location: str | None
    notes: list[NoteRead]
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class ApplicationListParams:
    page: int = 1
    size: int = 20
    search: str | None = None
    statuses: tuple[ApplicationStatus, ...] = ()
    company_id: uuid.UUID | None = None
    date_from: date | None = None
    date_to: date | None = None
    sort_by: ApplicationSortField = "application_date"
    order: SortOrder = "desc"
