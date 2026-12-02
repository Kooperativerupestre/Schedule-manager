from alembic import op

revision = "0000009"
down_revision = "0000008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE holidays (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            unit_id UUID NOT NULL
                REFERENCES units(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            period TSTZRANGE NOT NULL,

            CONSTRAINT valid_holiday_name CHECK (length(btrim(name)) > 0),
            CONSTRAINT valid_holiday_period CHECK (
                NOT isempty(period)
                AND NOT lower_inf(period)
                AND NOT upper_inf(period)
                AND lower_inc(period)
                AND NOT upper_inc(period)
            ),
            CONSTRAINT no_overlapping_unit_holidays
                EXCLUDE USING gist (
                    unit_id WITH =,
                    period WITH &&
                )
        );
    """)


def downgrade() -> None:
    op.execute("DROP TABLE holidays;")
