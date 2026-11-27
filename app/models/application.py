import enum
import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.company import Company
    from app.models.user import User


class ApplicationStatus(enum.StrEnum):
    WISHLIST = "wishlist"
    APPLIED = "applied"
    INTERVIEW = "interview"
    OFFER = "offer"
    REJECTED = "rejected"


application_status_enum = Enum(
    ApplicationStatus,
    name="application_status",
    values_callable=lambda statuses: [status.value for status in statuses],
)


class JobApplication(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "job_applications"
    __table_args__ = (
        CheckConstraint("salary_min IS NULL OR salary_min >= 0", name="salary_min_non_negative"),
        CheckConstraint("salary_max IS NULL OR salary_max >= 0", name="salary_max_non_negative"),
        CheckConstraint(
            "salary_min IS NULL OR salary_max IS NULL OR salary_min <= salary_max",
            name="salary_range_valid",
        ),
        Index("ix_job_applications_user_id_status", "user_id", "status"),
        Index("ix_job_applications_user_id_application_date", "user_id", "application_date"),
        Index(
            "ix_job_applications_position_trgm",
            "position",
            postgresql_using="gin",
            postgresql_ops={"position": "gin_trgm_ops"},
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="RESTRICT"), index=True
    )
    position: Mapped[str] = mapped_column(String(255))
    job_description: Mapped[str | None] = mapped_column(Text)
    application_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[ApplicationStatus] = mapped_column(application_status_enum)
    salary_min: Mapped[int | None] = mapped_column(Integer)
    salary_max: Mapped[int | None] = mapped_column(Integer)
    salary_currency: Mapped[str | None] = mapped_column(String(3))
    job_url: Mapped[str | None] = mapped_column(String(2048))
    location: Mapped[str | None] = mapped_column(String(255))

    user: Mapped["User"] = relationship(back_populates="applications", lazy="raise")
    company: Mapped["Company"] = relationship(back_populates="applications", lazy="joined")
    notes: Mapped[list["ApplicationNote"]] = relationship(
        back_populates="application",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ApplicationNote.created_at.desc()",
        lazy="raise",
    )
    status_history: Mapped[list["ApplicationStatusChange"]] = relationship(
        back_populates="application",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ApplicationStatusChange.changed_at",
        lazy="raise",
    )


class ApplicationNote(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "application_notes"
    __table_args__ = (
        Index("ix_application_notes_application_id_created_at", "application_id", "created_at"),
    )

    application_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("job_applications.id", ondelete="CASCADE")
    )
    content: Mapped[str] = mapped_column(Text)

    application: Mapped[JobApplication] = relationship(back_populates="notes", lazy="raise")


class ApplicationStatusChange(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "application_status_history"
    __table_args__ = (
        Index(
            "ix_application_status_history_application_id_changed_at",
            "application_id",
            "changed_at",
        ),
        Index("ix_application_status_history_to_status", "to_status"),
    )

    application_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("job_applications.id", ondelete="CASCADE")
    )
    from_status: Mapped[ApplicationStatus | None] = mapped_column(application_status_enum)
    to_status: Mapped[ApplicationStatus] = mapped_column(application_status_enum)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    application: Mapped[JobApplication] = relationship(
        back_populates="status_history", lazy="raise"
    )
