import uuid
from datetime import date

from sqlalchemy import extract, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import utcnow
from app.models import ApplicationStatus, ApplicationStatusChange, JobApplication
from app.schemas.stats import (
    ConversionStats,
    MonthlyCount,
    MonthlyStats,
    StatsSummary,
    StatusBreakdown,
    StatusCount,
)

_SUBMITTED_STATUSES = (
    ApplicationStatus.APPLIED,
    ApplicationStatus.INTERVIEW,
    ApplicationStatus.OFFER,
    ApplicationStatus.REJECTED,
)
_INTERVIEW_STATUSES = (ApplicationStatus.INTERVIEW, ApplicationStatus.OFFER)


def _rate(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 4) if denominator else 0.0


def _shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    index = year * 12 + (month - 1) + delta
    return index // 12, index % 12 + 1


class StatsService:
    def __init__(self, session: AsyncSession, user_id: uuid.UUID) -> None:
        self.session = session
        self.user_id = user_id

    async def status_breakdown(self) -> StatusBreakdown:
        rows = await self.session.execute(
            select(JobApplication.status, func.count())
            .where(JobApplication.user_id == self.user_id)
            .group_by(JobApplication.status)
        )
        counts = dict(rows.all())
        by_status = [
            StatusCount(status=status, count=counts.get(status, 0)) for status in ApplicationStatus
        ]
        return StatusBreakdown(total=sum(counts.values()), by_status=by_status)

    async def conversion(self) -> ConversionStats:
        """Funnel metrics based on status history, so later rejections do not hide interviews."""
        submitted = await self._count_reached(_SUBMITTED_STATUSES)
        interviewed = await self._count_reached(_INTERVIEW_STATUSES)
        offers = await self._count_reached((ApplicationStatus.OFFER,))
        return ConversionStats(
            submitted=submitted,
            reached_interview=interviewed,
            received_offer=offers,
            interview_conversion_rate=_rate(interviewed, submitted),
            offer_rate=_rate(offers, submitted),
        )

    async def monthly(self, months: int) -> MonthlyStats:
        today = utcnow().date()
        start_year, start_month = _shift_month(today.year, today.month, -(months - 1))
        start = date(start_year, start_month, 1)

        year_col = extract("year", JobApplication.application_date)
        month_col = extract("month", JobApplication.application_date)
        rows = await self.session.execute(
            select(year_col, month_col, func.count())
            .where(
                JobApplication.user_id == self.user_id,
                JobApplication.application_date >= start,
                JobApplication.application_date <= today,
            )
            .group_by(year_col, month_col)
        )
        counts = {(int(year), int(month)): count for year, month, count in rows}

        result = []
        for offset in range(months):
            year, month = _shift_month(start_year, start_month, offset)
            result.append(
                MonthlyCount(month=f"{year:04d}-{month:02d}", count=counts.get((year, month), 0))
            )
        return MonthlyStats(months=result)

    async def summary(self) -> StatsSummary:
        breakdown = await self.status_breakdown()
        return StatsSummary(
            total_applications=breakdown.total,
            by_status=breakdown.by_status,
            conversion=await self.conversion(),
        )

    async def _count_reached(self, statuses: tuple[ApplicationStatus, ...]) -> int:
        count = await self.session.scalar(
            select(func.count(func.distinct(ApplicationStatusChange.application_id)))
            .join(JobApplication, ApplicationStatusChange.application_id == JobApplication.id)
            .where(
                JobApplication.user_id == self.user_id,
                ApplicationStatusChange.to_status.in_(statuses),
            )
        )
        return count or 0
