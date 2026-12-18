"""create monthly booking partitions around migration date

Revision ID: 0003
Revises: 0002
"""
from datetime import date
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def _month_start(year: int, month: int) -> date:
    return date(year, month, 1)


def _add_month(value: date) -> date:
    if value.month == 12:
        return date(value.year + 1, 1, 1)
    return date(value.year, value.month + 1, 1)


def upgrade():
    op.execute(
        "INSERT INTO booking_idempotency "
        "(user_id, idempotency_key, booking_id, booking_created_at) "
        "SELECT DISTINCT ON (user_id, idempotency_key) "
        "user_id, idempotency_key, id, created_at FROM bookings "
        "ORDER BY user_id, idempotency_key, created_at, id "
        "ON CONFLICT (user_id, idempotency_key) DO NOTHING"
    )
    current_month = _month_start(date.today().year, date.today().month)
    for _ in range(2):
        following_month = _add_month(current_month)
        partition = f"bookings_{current_month:%Y_%m}"
        buffer = f"booking_partition_buffer_{current_month:%Y_%m}"
        op.execute(
            f"CREATE TEMP TABLE {buffer} ON COMMIT DROP AS "
            f"SELECT * FROM bookings_default "
            f"WHERE created_at >= '{current_month.isoformat()}' "
            f"AND created_at < '{following_month.isoformat()}'"
        )
        op.execute(
            f"DELETE FROM bookings_default "
            f"WHERE created_at >= '{current_month.isoformat()}' "
            f"AND created_at < '{following_month.isoformat()}'"
        )
        op.execute(
            f"CREATE TABLE IF NOT EXISTS {partition} PARTITION OF bookings "
            f"FOR VALUES FROM ('{current_month.isoformat()}') "
            f"TO ('{following_month.isoformat()}')"
        )
        op.execute(f"INSERT INTO bookings SELECT * FROM {buffer}")
        op.execute(f"DROP TABLE {buffer}")
        current_month = following_month


def downgrade():
    pass
