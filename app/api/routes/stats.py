from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import StatsServiceDep
from app.schemas.common import error_responses
from app.schemas.stats import ConversionStats, MonthlyStats, StatsSummary, StatusBreakdown

router = APIRouter(prefix="/stats", tags=["Statistics"], responses=error_responses(401))


@router.get(
    "/summary",
    response_model=StatsSummary,
    summary="Totals, status breakdown, interview conversion and offer rate",
)
async def get_summary(service: StatsServiceDep) -> StatsSummary:
    return await service.summary()


@router.get(
    "/status-breakdown",
    response_model=StatusBreakdown,
    summary="Total applications and count per status",
)
async def get_status_breakdown(service: StatsServiceDep) -> StatusBreakdown:
    return await service.status_breakdown()


@router.get(
    "/conversion",
    response_model=ConversionStats,
    summary="Interview conversion rate and offer rate",
    description=(
        "Rates are computed from status history over applications that left the wishlist. "
        "An application rejected after an interview still counts as having reached an interview."
    ),
)
async def get_conversion(service: StatsServiceDep) -> ConversionStats:
    return await service.conversion()


@router.get(
    "/monthly",
    response_model=MonthlyStats,
    responses=error_responses(422),
    summary="Applications per month, including empty months",
)
async def get_monthly(
    service: StatsServiceDep,
    months: Annotated[int, Query(ge=1, le=60, description="Number of months to include")] = 12,
) -> MonthlyStats:
    return await service.monthly(months)
