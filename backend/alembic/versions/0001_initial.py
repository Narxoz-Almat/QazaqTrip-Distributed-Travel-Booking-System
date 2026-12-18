"""initial qazaqtrip schema

Revision ID: 0001
Revises:
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("full_name", sa.String(255), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("email"))
    op.create_index("ix_users_email", "users", ["email"], unique=False)

    op.create_table("destinations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("region", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("image_url", sa.String(1024)),
        sa.UniqueConstraint("name"))
    op.create_index("ix_destinations_region", "destinations", ["region"])

    op.create_table("tours",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("destination_id", sa.Integer(), sa.ForeignKey("destinations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("price", sa.Numeric(12, 2), nullable=False),
        sa.Column("total_seats", sa.Integer(), nullable=False),
        sa.Column("available_seats", sa.Integer(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("total_seats >= 0", name="ck_tours_total_seats"),
        sa.CheckConstraint("available_seats >= 0", name="ck_tours_available_seats"),
        sa.CheckConstraint("available_seats <= total_seats", name="ck_tours_seat_range"),
        sa.CheckConstraint("end_date >= start_date", name="ck_tours_dates"))
    op.create_index("ix_tours_destination_id", "tours", ["destination_id"])
    op.create_index("ix_tours_title_search", "tours", ["title"])
    op.create_index("ix_tours_start_end", "tours", ["start_date", "end_date"])

    op.execute("CREATE TABLE bookings (id SERIAL NOT NULL, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, tour_id INTEGER NOT NULL REFERENCES tours(id) ON DELETE RESTRICT, seats INTEGER NOT NULL CHECK (seats > 0), total_price NUMERIC(12,2) NOT NULL CHECK (total_price >= 0), status VARCHAR(32) NOT NULL, idempotency_key VARCHAR(255) NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(), CONSTRAINT uq_booking_user_idempotency UNIQUE (user_id, idempotency_key, created_at), PRIMARY KEY (id, created_at)) PARTITION BY RANGE (created_at)")
    op.execute("CREATE TABLE bookings_2026_01 PARTITION OF bookings FOR VALUES FROM ('2026-01-01') TO ('2026-02-01')")
    op.execute("CREATE TABLE bookings_2026_02 PARTITION OF bookings FOR VALUES FROM ('2026-02-01') TO ('2026-03-01')")
    op.execute("CREATE TABLE bookings_default PARTITION OF bookings DEFAULT")
    op.create_index("ix_bookings_user_id", "bookings", ["user_id"])
    op.create_index("ix_bookings_tour_id", "bookings", ["tour_id"])

    op.create_table("payments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("booking_id", sa.Integer(), nullable=False),
        sa.Column("booking_created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("amount", sa.Numeric(12,2), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("transaction_reference", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("transaction_reference"))
    op.create_index("ix_payments_booking_id", "payments", ["booking_id"])
    op.create_foreign_key(
        "fk_payments_booking_partition",
        "payments", "bookings",
        ["booking_id", "booking_created_at"], ["id", "created_at"],
        ondelete="CASCADE",
    )

    op.create_table("notifications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("is_read", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False))
    op.create_index("ix_notifications_user_id", "notifications", ["user_id"])

    op.create_table("outbox",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("event_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("routing_key", sa.String(64), nullable=False),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("event_id"))

    op.create_table("processed_events",
        sa.Column("event_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False))


def downgrade():
    for table in ("processed_events", "outbox", "notifications", "payments", "bookings", "tours", "destinations", "users"):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
