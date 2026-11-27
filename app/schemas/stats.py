from pydantic import BaseModel, Field

from app.models.application import ApplicationStatus


class StatusCount(BaseModel):
    status: ApplicationStatus
    count: int


class StatusBreakdown(BaseModel):
    total: int
    by_status: list[StatusCount]


class ConversionStats(BaseModel):
    submitted: int = Field(description="Applications that moved past the wishlist stage")
    reached_interview: int = Field(description="Submitted applications that reached an interview")
    received_offer: int = Field(description="Submitted applications that received an offer")
    interview_conversion_rate: float = Field(ge=0, le=1)
    offer_rate: float = Field(ge=0, le=1)


class MonthlyCount(BaseModel):
    month: str = Field(examples=["2026-11"])
    count: int


class MonthlyStats(BaseModel):
    months: list[MonthlyCount]


class StatsSummary(BaseModel):
    total_applications: int
    by_status: list[StatusCount]
    conversion: ConversionStats
