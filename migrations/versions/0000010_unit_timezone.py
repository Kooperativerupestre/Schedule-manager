from alembic import op

revision = "0000010"
down_revision = "0000009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE units ADD COLUMN IF NOT EXISTS timezone TEXT;")
    op.execute("""
        UPDATE units
        SET timezone = 'UTC'
        WHERE timezone IS NULL;
    """)
    op.execute("""
        ALTER TABLE units
        ALTER COLUMN timezone SET NOT NULL;
    """)
    op.execute("""
        ALTER TABLE units
        ADD CONSTRAINT valid_unit_timezone
        CHECK (length(btrim(timezone)) > 0);
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE units
        DROP CONSTRAINT valid_unit_timezone;
    """)
    op.execute("ALTER TABLE units DROP COLUMN timezone;")
