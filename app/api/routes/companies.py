import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.deps import CompanyServiceDep
from app.schemas.common import Page, error_responses
from app.schemas.company import CompanyCreate, CompanyRead, CompanyUpdate

router = APIRouter(prefix="/companies", tags=["Companies"], responses=error_responses(401))


@router.get(
    "",
    response_model=Page[CompanyRead],
    responses=error_responses(422),
    summary="List companies",
)
async def list_companies(
    service: CompanyServiceDep,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
    q: Annotated[str | None, Query(min_length=1, max_length=100, description="Name search")] = None,
) -> Page[CompanyRead]:
    items, total = await service.list_companies(page=page, size=size, search=q)
    return Page[CompanyRead].build(
        [CompanyRead.model_validate(item) for item in items], total, page, size
    )


@router.post(
    "",
    response_model=CompanyRead,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(409, 422),
    summary="Create a company",
)
async def create_company(data: CompanyCreate, service: CompanyServiceDep) -> CompanyRead:
    return CompanyRead.model_validate(await service.create(data))


@router.get(
    "/{company_id}",
    response_model=CompanyRead,
    responses=error_responses(404),
    summary="Get a company",
)
async def get_company(company_id: uuid.UUID, service: CompanyServiceDep) -> CompanyRead:
    return CompanyRead.model_validate(await service.get(company_id))


@router.patch(
    "/{company_id}",
    response_model=CompanyRead,
    responses=error_responses(404, 409, 422),
    summary="Update a company",
)
async def update_company(
    company_id: uuid.UUID, data: CompanyUpdate, service: CompanyServiceDep
) -> CompanyRead:
    return CompanyRead.model_validate(await service.update(company_id, data))


@router.delete(
    "/{company_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(404, 409),
    summary="Delete a company without applications",
)
async def delete_company(company_id: uuid.UUID, service: CompanyServiceDep) -> None:
    await service.delete(company_id)
