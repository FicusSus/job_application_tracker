import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import ApplicationServiceDep
from app.core.exceptions import DomainValidationError
from app.models import ApplicationStatus
from app.schemas.application import (
    ApplicationCreate,
    ApplicationListParams,
    ApplicationRead,
    ApplicationSortField,
    ApplicationUpdate,
    NoteCreate,
    NoteRead,
    NoteUpdate,
    SortOrder,
    StatusChangeRead,
)
from app.schemas.common import Page, error_responses

router = APIRouter(
    prefix="/applications", tags=["Job Applications"], responses=error_responses(401)
)


def application_list_params(
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
    q: Annotated[
        str | None,
        Query(min_length=1, max_length=100, description="Search by company name or position"),
    ] = None,
    statuses: Annotated[
        list[ApplicationStatus] | None,
        Query(alias="status", description="Filter by one or more statuses"),
    ] = None,
    company_id: Annotated[uuid.UUID | None, Query()] = None,
    date_from: Annotated[date | None, Query(description="Application date, inclusive")] = None,
    date_to: Annotated[date | None, Query(description="Application date, inclusive")] = None,
    sort_by: Annotated[ApplicationSortField, Query()] = "application_date",
    order: Annotated[SortOrder, Query()] = "desc",
) -> ApplicationListParams:
    if date_from is not None and date_to is not None and date_from > date_to:
        raise DomainValidationError(
            "Request validation failed",
            details=[
                {
                    "field": "query.date_from",
                    "message": "date_from must be on or before date_to",
                    "type": "date_range",
                }
            ],
        )
    return ApplicationListParams(
        page=page,
        size=size,
        search=q,
        statuses=tuple(statuses or ()),
        company_id=company_id,
        date_from=date_from,
        date_to=date_to,
        sort_by=sort_by,
        order=order,
    )


@router.get(
    "",
    response_model=Page[ApplicationRead],
    responses=error_responses(422),
    summary="List, search, filter and sort job applications",
)
async def list_applications(
    params: Annotated[ApplicationListParams, Depends(application_list_params)],
    service: ApplicationServiceDep,
) -> Page[ApplicationRead]:
    items, total = await service.list_applications(params)
    return Page[ApplicationRead].build(
        [ApplicationRead.model_validate(item) for item in items], total, params.page, params.size
    )


@router.post(
    "",
    response_model=ApplicationRead,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(404, 422),
    summary="Create a job application",
)
async def create_application(
    data: ApplicationCreate, service: ApplicationServiceDep
) -> ApplicationRead:
    return ApplicationRead.model_validate(await service.create(data))


@router.get(
    "/{application_id}",
    response_model=ApplicationRead,
    responses=error_responses(404),
    summary="Get a job application",
)
async def get_application(
    application_id: uuid.UUID, service: ApplicationServiceDep
) -> ApplicationRead:
    return ApplicationRead.model_validate(await service.get(application_id))


@router.patch(
    "/{application_id}",
    response_model=ApplicationRead,
    responses=error_responses(404, 422),
    summary="Update a job application",
)
async def update_application(
    application_id: uuid.UUID, data: ApplicationUpdate, service: ApplicationServiceDep
) -> ApplicationRead:
    return ApplicationRead.model_validate(await service.update(application_id, data))


@router.delete(
    "/{application_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(404),
    summary="Delete a job application",
)
async def delete_application(application_id: uuid.UUID, service: ApplicationServiceDep) -> None:
    await service.delete(application_id)


@router.get(
    "/{application_id}/history",
    response_model=list[StatusChangeRead],
    responses=error_responses(404),
    summary="Get the status change history of an application",
)
async def get_status_history(
    application_id: uuid.UUID, service: ApplicationServiceDep
) -> list[StatusChangeRead]:
    history = await service.status_history(application_id)
    return [StatusChangeRead.model_validate(change) for change in history]


@router.get(
    "/{application_id}/notes",
    response_model=list[NoteRead],
    responses=error_responses(404),
    summary="List notes of an application",
)
async def list_notes(application_id: uuid.UUID, service: ApplicationServiceDep) -> list[NoteRead]:
    return [NoteRead.model_validate(note) for note in await service.list_notes(application_id)]


@router.post(
    "/{application_id}/notes",
    response_model=NoteRead,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(404, 422),
    summary="Add a note to an application",
)
async def add_note(
    application_id: uuid.UUID, data: NoteCreate, service: ApplicationServiceDep
) -> NoteRead:
    return NoteRead.model_validate(await service.add_note(application_id, data.content))


@router.patch(
    "/{application_id}/notes/{note_id}",
    response_model=NoteRead,
    responses=error_responses(404, 422),
    summary="Edit a note",
)
async def update_note(
    application_id: uuid.UUID,
    note_id: uuid.UUID,
    data: NoteUpdate,
    service: ApplicationServiceDep,
) -> NoteRead:
    return NoteRead.model_validate(await service.update_note(application_id, note_id, data.content))


@router.delete(
    "/{application_id}/notes/{note_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(404),
    summary="Delete a note",
)
async def delete_note(
    application_id: uuid.UUID, note_id: uuid.UUID, service: ApplicationServiceDep
) -> None:
    await service.delete_note(application_id, note_id)
