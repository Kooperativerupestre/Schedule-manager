from alembic import op

revision = "0000012"
down_revision = "0000011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE workstation_availabilities
        DROP CONSTRAINT no_overlapping_workstation_availability;
    """)
    op.execute("""
        ALTER TABLE workstation_availabilities
        ALTER COLUMN period TYPE TSRANGE
        USING tsrange(
            lower(period) AT TIME ZONE 'UTC',
            upper(period) AT TIME ZONE 'UTC',
            '[)'
        );
    """)
    op.execute("""
        ALTER TABLE workstation_availabilities
        ADD CONSTRAINT no_overlapping_workstation_availability
        EXCLUDE USING gist (
            workstation_id WITH =,
            period WITH &&
        );
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE workstation_availabilities
        DROP CONSTRAINT no_overlapping_workstation_availability;
    """)
    op.execute("""
        ALTER TABLE workstation_availabilities
        ALTER COLUMN period TYPE TSTZRANGE
        USING tstzrange(
            lower(period) AT TIME ZONE 'UTC',
            upper(period) AT TIME ZONE 'UTC',
            '[)'
        );
    """)
    op.execute("""
        ALTER TABLE workstation_availabilities
        ADD CONSTRAINT no_overlapping_workstation_availability
        EXCLUDE USING gist (
            workstation_id WITH =,
            period WITH &&
        );
    """)
