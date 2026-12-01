from alembic import op

revision = "0000008"
down_revision = "0000007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TYPE workstation_exception_status AS ENUM ('open', 'closed');
    """)
    op.execute("""
        CREATE TABLE workstation_exceptions (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            workstation_id UUID NOT NULL
                REFERENCES workstations(id) ON DELETE CASCADE,
            period TSTZRANGE NOT NULL,
            status workstation_exception_status NOT NULL,

            CONSTRAINT valid_workstation_exception_period CHECK (
                NOT isempty(period)
                AND NOT lower_inf(period)
                AND NOT upper_inf(period)
                AND lower_inc(period)
                AND NOT upper_inc(period)
            ),
            CONSTRAINT no_overlapping_workstation_exceptions
                EXCLUDE USING gist (
                    workstation_id WITH =,
                    period WITH &&
                )
        );
    """)


def downgrade() -> None:
    op.execute("DROP TABLE workstation_exceptions;")
    op.execute("DROP TYPE workstation_exception_status;")
