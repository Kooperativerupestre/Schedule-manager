import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, text
from sqlalchemy.dialects.postgresql import (
    TSTZRANGE,
    UUID,
    ExcludeConstraint,
    Range,
)
from sqlalchemy.orm import Mapped, mapped_column

from schedule_manager.base_model import Base


class WorkstationAvailability(Base):
    __tablename__ = "workstation_availabilities"
    __table_args__ = (
        CheckConstraint(
            "NOT isempty(period) "
            "AND NOT lower_inf(period) "
            "AND NOT upper_inf(period) "
            "AND lower_inc(period) "
            "AND NOT upper_inc(period)",
            name="valid_workstation_availability_period",
        ),
        ExcludeConstraint(
            ("workstation_id", "="),
            ("period", "&&"),
            name="no_overlapping_workstation_availability",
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
