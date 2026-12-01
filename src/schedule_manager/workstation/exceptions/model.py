import uuid
from datetime import datetime
from enum import Enum

from sqlalchemy import CheckConstraint, ForeignKey, text
from sqlalchemy import Enum as SqlEnum
from sqlalchemy.dialects.postgresql import (
    TSTZRANGE,
    UUID,
    ExcludeConstraint,
    Range,
)
from sqlalchemy.orm import Mapped, mapped_column

from schedule_manager.base_model import Base


class WorkstationExceptionStatus(str, Enum):
    OPEN = "open"
    CLOSED = "closed"


class WorkstationException(Base):
    __tablename__ = "workstation_exceptions"
    __table_args__ = (
        CheckConstraint(
            "NOT isempty(period) "
            "AND NOT lower_inf(period) "
            "AND NOT upper_inf(period) "
            "AND lower_inc(period) "
            "AND NOT upper_inc(period)",
            name="valid_workstation_exception_period",
        ),
        ExcludeConstraint(
            ("workstation_id", "="),
            ("period", "&&"),
            name="no_overlapping_workstation_exceptions",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    workstation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workstations.id", ondelete="CASCADE"),
        nullable=False,
    )
    period: Mapped[Range[datetime]] = mapped_column(
        TSTZRANGE,
        nullable=False,
    )
    status: Mapped[WorkstationExceptionStatus] = mapped_column(
        SqlEnum(
            WorkstationExceptionStatus,
            name="workstation_exception_status",
            values_callable=lambda enum_type: [item.value for item in enum_type],
        ),
        nullable=False,
    )
