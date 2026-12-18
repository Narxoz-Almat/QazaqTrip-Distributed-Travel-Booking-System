"""global booking idempotency and search indexes

Revision ID: 0002
Revises: 0001
"""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "booking_idempotency",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.String(255), nullable=False),
        sa.Column("booking_id", sa.Integer(), nullable=False),
        sa.Column("booking_created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["booking_id", "booking_created_at"],
            ["bookings.id", "bookings.created_at"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "idempotency_key"),
    )
    op.execute(
        "INSERT INTO booking_idempotency "
        "(user_id, idempotency_key, booking_id, booking_created_at) "
        "SELECT DISTINCT ON (user_id, idempotency_key) "
        "user_id, idempotency_key, id, created_at FROM bookings "
        "ORDER BY user_id, idempotency_key, created_at, id "
        "ON CONFLICT (user_id, idempotency_key) DO NOTHING"
    )
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute(
        "CREATE INDEX ix_tours_title_trgm ON tours USING GIN (title gin_trgm_ops)"
    )
    op.create_index(
        "ix_notifications_user_created",
        "notifications",
        ["user_id", sa.text("created_at DESC")],
    )


def downgrade():
    op.drop_index("ix_notifications_user_created", table_name="notifications")
    op.execute("DROP INDEX IF EXISTS ix_tours_title_trgm")
    op.drop_table("booking_idempotency")
