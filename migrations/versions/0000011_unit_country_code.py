from alembic import op

revision = "0000011"
down_revision = "0000010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Holidays belong to one unit, so their country is derived from unit_id.
    # Storing it on both tables would duplicate data and allow mismatches.
    op.execute("""
        ALTER TABLE units
        ADD COLUMN country_code VARCHAR(2) NOT NULL;
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE units DROP COLUMN country_code;")
