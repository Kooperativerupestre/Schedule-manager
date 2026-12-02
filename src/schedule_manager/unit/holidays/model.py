import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Text, text
from sqlalchemy.dialects.postgresql import (
    TSTZRANGE,
    UUID,
    ExcludeConstraint,
    Range,
)
from sqlalchemy.orm import Mapped, mapped_column

from schedule_manager.base_model import Base


class Holiday(Base):
    __tablename__ = "holidays"
    __table_args__ = (
        CheckConstraint(
            "length(btrim(name)) > 0",
            name="valid_holiday_name",
        ),
        CheckConstraint(
            "NOT isempty(period) "
            "AND NOT lower_inf(period) "
            "AND NOT upper_inf(period) "
            "AND lower_inc(period) "
            "AND NOT upper_inc(period)",
            name="valid_holiday_period",
        ),
        ExcludeConstraint(
            ("unit_id", "="),
            ("period", "&&"),
            name="no_overlapping_unit_holidays",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    unit_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("units.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    period: Mapped[Range[datetime]] = mapped_column(
        TSTZRANGE,
        nullable=False,
    )
