from alembic import op

revision = "0000007"
down_revision = "0000006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist;")
    op.execute("""
        CREATE TABLE workstation_availabilities (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            workstation_id UUID NOT NULL
                REFERENCES workstations(id) ON DELETE CASCADE,
            period TSTZRANGE NOT NULL,

            CONSTRAINT valid_workstation_availability_period CHECK (
                NOT isempty(period)
                AND NOT lower_inf(period)
                AND NOT upper_inf(period)
                AND lower_inc(period)
                AND NOT upper_inc(period)
            ),
            CONSTRAINT no_overlapping_workstation_availability
                EXCLUDE USING gist (
                    workstation_id WITH =,
                    period WITH &&
                )
        );
    """)


def downgrade() -> None:
    op.execute("DROP TABLE workstation_availabilities;")
