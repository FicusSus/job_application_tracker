import uuid
from typing import Any

from sqlalchemy import ColumnElement, Select, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import contains_eager, selectinload

from app.core.exceptions import DomainValidationError, NotFoundError
from app.core.security import utcnow
from app.models import (
    ApplicationNote,
    ApplicationStatus,
    ApplicationStatusChange,
    Company,
    JobApplication,
)
from app.schemas.application import (
    ApplicationCreate,
    ApplicationListParams,
    ApplicationUpdate,
)
from app.services.companies import CompanyService
from app.services.utils import escape_like

_SORT_COLUMNS: dict[str, Any] = {
    "application_date": JobApplication.application_date,
    "created_at": JobApplication.created_at,
    "updated_at": JobApplication.updated_at,
    "position": func.lower(JobApplication.position),
    "company": Company.normalized_name,
}


class ApplicationService:
    def __init__(self, session: AsyncSession, user_id: uuid.UUID) -> None:
        self.session = session
        self.user_id = user_id
        self.companies = CompanyService(session, user_id)

    async def list_applications(
        self, params: ApplicationListParams
    ) -> tuple[list[JobApplication], int]:
        conditions = self._filter_conditions(params)

        total = await self.session.scalar(
            select(func.count(JobApplication.id)).join(JobApplication.company).where(*conditions)
        )

        sort_column = _SORT_COLUMNS[params.sort_by]
        ordering = sort_column.asc() if params.order == "asc" else sort_column.desc()
        query = (
            select(JobApplication)
            .join(JobApplication.company)
            .where(*conditions)
            .options(contains_eager(JobApplication.company), selectinload(JobApplication.notes))
            .order_by(ordering.nulls_last(), JobApplication.created_at.desc(), JobApplication.id)
            .offset((params.page - 1) * params.size)
            .limit(params.size)
        )
        items = await self.session.scalars(query)
        return list(items), total or 0

    async def get(self, application_id: uuid.UUID) -> JobApplication:
        application = await self.session.scalar(
            self._owned_query()
            .where(JobApplication.id == application_id)
            .options(selectinload(JobApplication.notes))
            .execution_options(populate_existing=True)
        )
        if application is None:
            raise NotFoundError("Job application not found")
        return application

    async def create(self, data: ApplicationCreate) -> JobApplication:
        company = await self._resolve_company(data.company_id, data.company_name)
        application = JobApplication(
            user_id=self.user_id,
            company_id=company.id,
            **data.model_dump(exclude={"company_id", "company_name"}),
        )
        self._default_application_date(application)
        self.session.add(application)
        await self.session.flush()
        self._record_status_change(application, None, application.status)
        await self.session.commit()
        return await self.get(application.id)

    async def update(self, application_id: uuid.UUID, data: ApplicationUpdate) -> JobApplication:
        application = await self.get(application_id)
        changes = data.model_dump(exclude_unset=True)

        company_id = changes.pop("company_id", None)
        company_name = changes.pop("company_name", None)
        if company_id is not None or company_name is not None:
            company = await self._resolve_company(company_id, company_name)
            application.company_id = company.id

        salary_min = changes.get("salary_min", application.salary_min)
        salary_max = changes.get("salary_max", application.salary_max)
        if salary_min is not None and salary_max is not None and salary_min > salary_max:
            raise DomainValidationError("salary_min must be less than or equal to salary_max")

        previous_status = application.status
        for field, value in changes.items():
            setattr(application, field, value)

        if application.status != previous_status:
            self._record_status_change(application, previous_status, application.status)
        self._default_application_date(application)

        await self.session.commit()
        return await self.get(application.id)

    async def delete(self, application_id: uuid.UUID) -> None:
        application = await self.get(application_id)
        await self.session.delete(application)
        await self.session.commit()

    async def list_notes(self, application_id: uuid.UUID) -> list[ApplicationNote]:
        await self._ensure_owned(application_id)
        notes = await self.session.scalars(
            select(ApplicationNote)
            .where(ApplicationNote.application_id == application_id)
            .order_by(ApplicationNote.created_at.desc(), ApplicationNote.id)
        )
        return list(notes)

    async def add_note(self, application_id: uuid.UUID, content: str) -> ApplicationNote:
        await self._ensure_owned(application_id)
        note = ApplicationNote(application_id=application_id, content=content)
        self.session.add(note)
        await self.session.commit()
        return note

    async def update_note(
        self, application_id: uuid.UUID, note_id: uuid.UUID, content: str
    ) -> ApplicationNote:
        note = await self._get_note(application_id, note_id)
        note.content = content
        await self.session.commit()
        return note

    async def delete_note(self, application_id: uuid.UUID, note_id: uuid.UUID) -> None:
        note = await self._get_note(application_id, note_id)
        await self.session.delete(note)
        await self.session.commit()

    async def status_history(self, application_id: uuid.UUID) -> list[ApplicationStatusChange]:
        await self._ensure_owned(application_id)
        history = await self.session.scalars(
            select(ApplicationStatusChange)
            .where(ApplicationStatusChange.application_id == application_id)
            .order_by(ApplicationStatusChange.changed_at, ApplicationStatusChange.id)
        )
        return list(history)

    def _owned_query(self) -> Select[tuple[JobApplication]]:
        return select(JobApplication).where(JobApplication.user_id == self.user_id)

    def _filter_conditions(self, params: ApplicationListParams) -> list[ColumnElement[bool]]:
        conditions: list[ColumnElement[bool]] = [JobApplication.user_id == self.user_id]
        if params.statuses:
            conditions.append(JobApplication.status.in_(params.statuses))
        if params.company_id is not None:
            conditions.append(JobApplication.company_id == params.company_id)
        if params.date_from is not None:
            conditions.append(JobApplication.application_date >= params.date_from)
        if params.date_to is not None:
            conditions.append(JobApplication.application_date <= params.date_to)
        if params.search:
            pattern = f"%{escape_like(params.search)}%"
            conditions.append(
                or_(
                    JobApplication.position.ilike(pattern, escape="\\"),
                    Company.name.ilike(pattern, escape="\\"),
                )
            )
        return conditions

    async def _ensure_owned(self, application_id: uuid.UUID) -> None:
        owned = await self.session.scalar(
            select(
                exists().where(
                    JobApplication.id == application_id, JobApplication.user_id == self.user_id
                )
            )
        )
        if not owned:
            raise NotFoundError("Job application not found")

    async def _get_note(self, application_id: uuid.UUID, note_id: uuid.UUID) -> ApplicationNote:
        note = await self.session.scalar(
            select(ApplicationNote)
            .join(JobApplication, ApplicationNote.application_id == JobApplication.id)
            .where(
                ApplicationNote.id == note_id,
                ApplicationNote.application_id == application_id,
                JobApplication.user_id == self.user_id,
            )
        )
        if note is None:
            raise NotFoundError("Note not found")
        return note

    async def _resolve_company(
        self, company_id: uuid.UUID | None, company_name: str | None
    ) -> Company:
        if company_id is not None:
            return await self.companies.get(company_id)
        if company_name is not None:
            return await self.companies.get_or_create_by_name(company_name)
        raise DomainValidationError("Provide company_id or company_name")

    def _record_status_change(
        self,
        application: JobApplication,
        from_status: ApplicationStatus | None,
        to_status: ApplicationStatus,
    ) -> None:
        self.session.add(
            ApplicationStatusChange(
                application_id=application.id, from_status=from_status, to_status=to_status
            )
        )

    @staticmethod
    def _default_application_date(application: JobApplication) -> None:
        if (
            application.status != ApplicationStatus.WISHLIST
            and application.application_date is None
        ):
            application.application_date = utcnow().date()
