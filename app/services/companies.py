import uuid

from sqlalchemy import exists, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError
from app.models import Company, JobApplication, normalize_company_name
from app.schemas.company import CompanyCreate, CompanyUpdate
from app.services.utils import escape_like


class CompanyService:
    def __init__(self, session: AsyncSession, user_id: uuid.UUID) -> None:
        self.session = session
        self.user_id = user_id

    async def list_companies(
        self, *, page: int, size: int, search: str | None = None
    ) -> tuple[list[Company], int]:
        query = select(Company).where(Company.user_id == self.user_id)
        if search:
            query = query.where(Company.name.ilike(f"%{escape_like(search)}%", escape="\\"))

        total = await self.session.scalar(select(func.count()).select_from(query.subquery()))
        items = await self.session.scalars(
            query.order_by(Company.normalized_name, Company.id)
            .offset((page - 1) * size)
            .limit(size)
        )
        return list(items), total or 0

    async def get(self, company_id: uuid.UUID) -> Company:
        company = await self.session.scalar(
            select(Company).where(Company.id == company_id, Company.user_id == self.user_id)
        )
        if company is None:
            raise NotFoundError("Company not found")
        return company

    async def create(self, data: CompanyCreate) -> Company:
        company = Company(user_id=self.user_id, **data.model_dump(exclude={"name"}))
        company.rename(data.name)
        self.session.add(company)
        await self._commit_or_conflict()
        return company

    async def update(self, company_id: uuid.UUID, data: CompanyUpdate) -> Company:
        company = await self.get(company_id)
        changes = data.model_dump(exclude_unset=True)
        if "name" in changes:
            company.rename(changes.pop("name"))
        for field, value in changes.items():
            setattr(company, field, value)
        await self._commit_or_conflict()
        return company

    async def delete(self, company_id: uuid.UUID) -> None:
        company = await self.get(company_id)
        has_applications = await self.session.scalar(
            select(exists().where(JobApplication.company_id == company.id))
        )
        if has_applications:
            raise ConflictError("Company has job applications; delete or reassign them first")
        await self.session.delete(company)
        await self.session.commit()

    async def get_or_create_by_name(self, name: str) -> Company:
        """Returns the user's company with this name, creating it atomically if missing."""
        normalized = normalize_company_name(name)
        await self.session.execute(
            insert(Company)
            .values(id=uuid.uuid4(), user_id=self.user_id, name=name, normalized_name=normalized)
            .on_conflict_do_nothing(index_elements=["user_id", "normalized_name"])
        )
        company = await self.session.scalar(
            select(Company).where(
                Company.user_id == self.user_id, Company.normalized_name == normalized
            )
        )
        if company is None:
            raise RuntimeError("Company upsert did not produce a row")
        return company

    async def _commit_or_conflict(self) -> None:
        try:
            await self.session.commit()
        except IntegrityError as exc:
            await self.session.rollback()
            raise ConflictError("A company with this name already exists") from exc
