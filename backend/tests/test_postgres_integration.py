import json
import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from threading import Barrier

import pika
import pytest
import redis
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, text
from app import cache, main, messaging
from app.config import settings
from app.database import SessionLocal, engine
from app.models import (
    Booking, BookingIdempotency, BookingStatus, Destination, Notification,
    Outbox, Payment, ProcessedEvent, Tour, User,
)


pytestmark = pytest.mark.skipif(
    os.getenv("RUN_POSTGRES_INTEGRATION") != "1" or engine.dialect.name != "postgresql",
    reason="Requires RUN_POSTGRES_INTEGRATION=1 and a migrated PostgreSQL database",
)

client = TestClient(main.app)
error_client = TestClient(main.app, raise_server_exceptions=False)


def register_account(email: str, password: str = "StrongPass123"):
    response = client.post(
        "/api/auth/register",
        json={"full_name": "Integration Guest", "email": email, "password": password},
    )
    assert response.status_code == 201, response.text
    result = client.post("/api/auth/login", json={"email": email, "password": password})
    assert result.status_code == 200, result.text
    return response.json()["id"], result.json()["access_token"]


@pytest.fixture
def scenario():
    suffix = uuid.uuid4().hex
    user_id, token = register_account(f"{suffix}@test.example")
    db = SessionLocal()
    destination = Destination(
        name=f"Test Destination {suffix}",
        region="Integration Region",
        description="A destination created by a disposable integration test.",
    )
    db.add(destination)
    db.flush()
    tour = Tour(
        destination_id=destination.id,
        title=f"Integration Tour {suffix}",
        description="Temporary concurrency and API test tour.",
        price=12000,
        total_seats=5,
        available_seats=5,
        start_date=date(2027, 6, 1),
        end_date=date(2027, 6, 3),
    )
    db.add(tour)
    db.commit()
    data = {
        "user_id": user_id,
        "user_ids": [user_id],
        "event_ids": [],
        "token": token,
        "tour_id": tour.id,
        "destination_id": destination.id,
        "suffix": suffix,
    }
    db.close()
    yield data

    cleanup = SessionLocal()
    for owned_user_id in data["user_ids"]:
        cleanup.execute(delete(Notification).where(Notification.user_id == owned_user_id))
        cleanup.execute(delete(BookingIdempotency).where(BookingIdempotency.user_id == owned_user_id))
        cleanup.execute(delete(User).where(User.id == owned_user_id))
    cleanup.execute(delete(Tour).where(Tour.id == data["tour_id"]))
    cleanup.execute(delete(Destination).where(Destination.id == data["destination_id"]))
    for owned_user_id in data["user_ids"]:
        cleanup.execute(delete(Outbox).where(Outbox.payload.contains(f'"user_id": {owned_user_id}')))
    for event_id in data["event_ids"]:
        cleanup.execute(delete(ProcessedEvent).where(ProcessedEvent.event_id == uuid.UUID(event_id)))
    cleanup.commit()
    cleanup.close()


def auth(token: str):
    return {"Authorization": f"Bearer {token}"}


def post_booking(token: str, tour_id: int, key: str, seats: int = 1):
    return client.post(
        "/api/bookings",
        headers=auth(token),
        json={"tour_id": tour_id, "seats": seats, "idempotency_key": key},
    )


def get_state(tour_id: int, user_id: int | None = None):
    db = SessionLocal()
    tour = db.get(Tour, tour_id)
    booking_stmt = select(Booking).where(Booking.tour_id == tour_id)
    if user_id is not None:
        booking_stmt = booking_stmt.where(Booking.user_id == user_id)
    bookings = db.scalars(booking_stmt).all()
    state = (tour.available_seats, [booking.seats for booking in bookings])
    db.close()
    return state


def test_registration_login_tour_search_and_booking_idempotency(scenario):
    duplicate = client.post(
        "/api/auth/register",
        json={
            "full_name": "Duplicate Guest",
            "email": f"{scenario['suffix']}@test.example",
            "password": "StrongPass123",
        },
    )
    assert duplicate.status_code == 409
    assert client.get("/api/auth/me", headers=auth(scenario["token"])).status_code == 200

    results = client.get(
        "/api/tours",
        params={"q": "Integration Tour", "region": "Integration Region"},
    )
    assert results.status_code == 200
    assert any(tour["id"] == scenario["tour_id"] for tour in results.json())

    first = post_booking(scenario["token"], scenario["tour_id"], "duplicate-booking-key-001")
    again = post_booking(scenario["token"], scenario["tour_id"], "duplicate-booking-key-001")
    assert first.status_code == 201
    assert again.status_code == 201
    assert again.json()["id"] == first.json()["id"]
    assert get_state(scenario["tour_id"])[0] == 4
    assert client.get(f"/api/bookings/{first.json()['id']}", headers=auth(scenario["token"])).status_code == 200

    barrier = Barrier(2)

    def repeat_same_key(_index):
        barrier.wait(timeout=10)
        return post_booking(
            scenario["token"],
            scenario["tour_id"],
            "concurrent-duplicate-booking-key",
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        repeated = list(pool.map(repeat_same_key, range(2)))
    assert [response.status_code for response in repeated] == [201, 201]
    assert repeated[0].json()["id"] == repeated[1].json()["id"]
    assert get_state(scenario["tour_id"])[0] == 3


def test_concurrent_bookings_never_oversell_five_seats(scenario):
    account_tokens = [(scenario["user_id"], scenario["token"])]
    for index in range(9):
        user_id, token = register_account(f"{scenario['suffix']}-{index}@test.example")
        scenario["user_ids"].append(user_id)
        account_tokens.append((user_id, token))

    barrier = Barrier(len(account_tokens))

    def request_booking(index_and_account):
        index, (_, token) = index_and_account
        barrier.wait(timeout=20)
        return post_booking(
            token,
            scenario["tour_id"],
            f"concurrent-booking-{scenario['suffix']}-{index}",
        )

    with ThreadPoolExecutor(max_workers=len(account_tokens)) as pool:
        responses = list(pool.map(request_booking, enumerate(account_tokens)))

    statuses = [response.status_code for response in responses]
    assert statuses.count(201) == 5, statuses
    assert statuses.count(409) == len(account_tokens) - 5, statuses
    available_seats, bookings = get_state(scenario["tour_id"])
    successful_seats = sum(bookings)
    assert successful_seats == 5
    assert available_seats == 0
    assert available_seats >= 0
    expected_partition = f"bookings_{datetime.now(timezone.utc):%Y_%m}"
    db = SessionLocal()
    stored_partition = db.scalar(text(
        "SELECT tableoid::regclass::text FROM bookings WHERE tour_id = :tour_id LIMIT 1"
    ), {"tour_id": scenario["tour_id"]})
    db.close()
    assert stored_partition == expected_partition
    print(
        f"Concurrent booking proof: {statuses.count(201)} accepted, "
        f"{statuses.count(409)} rejected; sold={successful_seats}/5; "
        f"available={available_seats}; partition={stored_partition}."
    )


def test_booking_transaction_rolls_back_if_event_creation_fails(scenario, monkeypatch):
    monkeypatch.setattr(main, "make_event", lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("injected")))
    response = error_client.post(
        "/api/bookings",
        headers=auth(scenario["token"]),
        json={
            "tour_id": scenario["tour_id"],
            "seats": 1,
            "idempotency_key": "rollback-booking-key-001",
        },
    )
    assert response.status_code == 500
    available_seats, bookings = get_state(scenario["tour_id"], scenario["user_id"])
    assert available_seats == 5
    assert bookings == []


def test_payment_success_failure_idempotency_and_transaction_rollback(scenario, monkeypatch):
    booking = post_booking(scenario["token"], scenario["tour_id"], "payment-booking-key-001").json()
    successful_request = {
        "booking_id": booking["id"],
        "idempotency_key": "payment-idempotency-key-001",
        "simulate_success": True,
    }
    payment = client.post("/api/payments", headers=auth(scenario["token"]), json=successful_request)
    duplicate = client.post("/api/payments", headers=auth(scenario["token"]), json=successful_request)
    assert payment.status_code == duplicate.status_code == 200
    assert payment.json()["id"] == duplicate.json()["id"]
    assert payment.json()["status"] == "COMPLETED"
    assert client.get(f"/api/payments/{payment.json()['id']}", headers=auth(scenario["token"])).status_code == 200
    assert client.post(
        "/api/payments",
        headers=auth(scenario["token"]),
        json={**successful_request, "idempotency_key": "different-payment-key-002"},
    ).status_code == 409

    failed_booking = post_booking(
        scenario["token"], scenario["tour_id"], "payment-failed-booking-key-01"
    ).json()
    failed = client.post(
        "/api/payments",
        headers=auth(scenario["token"]),
        json={
            "booking_id": failed_booking["id"],
            "idempotency_key": "payment-failure-key-001",
            "simulate_success": False,
        },
    )
    assert failed.status_code == 200
    assert failed.json()["status"] == "FAILED"

    rollback_booking = post_booking(
        scenario["token"], scenario["tour_id"], "payment-rollback-booking-key"
    ).json()
    monkeypatch.setattr(main, "make_event", lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("injected")))
    response = error_client.post(
        "/api/payments",
        headers=auth(scenario["token"]),
        json={
            "booking_id": rollback_booking["id"],
            "idempotency_key": "payment-rollback-idempotency",
            "simulate_success": True,
        },
    )
    assert response.status_code == 500
    db = SessionLocal()
    persisted_booking = db.scalar(select(Booking).where(Booking.id == rollback_booking["id"]))
    persisted_payments = db.scalars(select(Payment).where(Payment.booking_id == rollback_booking["id"])).all()
    assert persisted_booking.status == BookingStatus.PENDING.value
    assert persisted_payments == []
    db.close()


def test_cancellation_restores_seats_once_and_notification_is_consumed(scenario):
    response = post_booking(scenario["token"], scenario["tour_id"], "cancel-booking-key-001")
    assert response.status_code == 201
    booking_id = response.json()["id"]
    first_cancel = client.post(f"/api/bookings/{booking_id}/cancel", headers=auth(scenario["token"]))
    repeated_cancel = client.post(f"/api/bookings/{booking_id}/cancel", headers=auth(scenario["token"]))
    assert first_cancel.status_code == repeated_cancel.status_code == 200
    assert get_state(scenario["tour_id"])[0] == 5

    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        result = client.get("/api/notifications", headers=auth(scenario["token"]))
        if result.status_code == 200 and result.json():
            break
        time.sleep(0.2)
    assert result.status_code == 200
    assert {item["event_type"] for item in result.json()} >= {"booking.created", "booking.cancelled"}
    notification = result.json()[0]
    marked = client.patch(
        f"/api/notifications/{notification['id']}/read",
        headers=auth(scenario["token"]),
    )
    assert marked.status_code == 200
    assert marked.json()["is_read"] is True


def test_rabbitmq_duplicate_event_delivery_is_idempotent(scenario):
    event_id = str(uuid.uuid4())
    scenario["event_ids"].append(event_id)
    event = {
        "event_id": event_id,
        "event_type": "booking.created",
        "occurred_at": "2026-12-18T00:00:00+00:00",
        "payload": {
            "booking_id": 910000,
            "user_id": scenario["user_id"],
            "tour_id": scenario["tour_id"],
            "seats": 1,
        },
    }
    messaging.publish_event(event)
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        db = SessionLocal()
        processed = db.get(ProcessedEvent, uuid.UUID(event_id))
        db.close()
        if processed:
            break
        time.sleep(0.2)
    assert processed is not None

    messaging.publish_event(event)
    time.sleep(1)
    db = SessionLocal()
    count = db.scalar(
        select(func.count()).select_from(Notification).where(
            Notification.user_id == scenario["user_id"],
            Notification.event_type == "booking.created",
            Notification.message.contains("910000"),
        )
    )
    db.close()
    assert count == 1


def test_rabbitmq_consumer_retries_then_dead_letters(scenario):
    event_id = str(uuid.uuid4())
    event = {
        "event_id": event_id,
        "event_type": "booking.created",
        "occurred_at": "2026-12-18T00:00:00+00:00",
        "payload": {
            "booking_id": 920000,
            "user_id": 2147483647,
            "tour_id": scenario["tour_id"],
            "seats": 1,
        },
    }
    connection = pika.BlockingConnection(pika.URLParameters(settings.rabbitmq_url))
    channel = connection.channel()
    test_dlq = channel.queue_declare(queue="", exclusive=True, auto_delete=True).method.queue
    channel.queue_bind(exchange="qazaqtrip.dlx", queue=test_dlq, routing_key="#")
    messaging.publish_event(event)
    deadline = time.monotonic() + 25
    try:
        while time.monotonic() < deadline:
            method, properties, body = channel.basic_get(
                queue=test_dlq,
                auto_ack=False,
            )
            if method is None:
                time.sleep(0.25)
                continue
            delivered = json.loads(body)
            channel.basic_ack(delivery_tag=method.delivery_tag)
            if delivered["event_id"] == event_id:
                assert properties.headers["x-retry-count"] == 3
                break
        else:
            pytest.fail("The invalid notification was not moved to the dead-letter queue")
    finally:
        connection.close()


def test_rabbitmq_publisher_retries_and_raises_after_limit(monkeypatch):
    attempts = []

    def fail_connection(_params):
        attempts.append(1)
        raise pika.exceptions.AMQPConnectionError("injected connection failure")

    monkeypatch.setattr(messaging.pika, "BlockingConnection", fail_connection)
    monkeypatch.setattr(messaging.time, "sleep", lambda _seconds: None)
    with pytest.raises(RuntimeError, match="Could not publish event"):
        messaging.publish_event({"event_id": str(uuid.uuid4()), "event_type": "booking.created"})
    assert len(attempts) == 5


def test_redis_ttl_invalidation_and_database_fallback(scenario, monkeypatch):
    query = f"Integration Tour {scenario['suffix']}"
    response = client.get("/api/tours", params={"q": query})
    assert response.status_code == 200
    key = f"tours:{query}:None:None:None:None:None:1:20"
    ttl = cache.get_redis().ttl(key)
    assert 0 < ttl <= 60
    assert cache.cache_get(key)[0]["available_seats"] == 5

    booking = post_booking(
        scenario["token"], scenario["tour_id"], "cache-invalidation-booking-key"
    )
    assert booking.status_code == 201
    assert cache.get_redis().exists(key) == 0
    refreshed = client.get("/api/tours", params={"q": query})
    assert refreshed.status_code == 200
    assert refreshed.json()[0]["available_seats"] == 4

    monkeypatch.setattr(cache, "get_redis", lambda: (_ for _ in ()).throw(redis.ConnectionError("injected")))
    fallback = client.get("/api/tours", params={"q": query})
    assert fallback.status_code == 200
    assert next(item for item in fallback.json() if item["id"] == scenario["tour_id"])["available_seats"] == 4


def test_partition_catalog_and_query_pruning():
    current_month = date.today().replace(day=1)
    next_month = (
        date(current_month.year + 1, 1, 1)
        if current_month.month == 12
        else date(current_month.year, current_month.month + 1, 1)
    )
    following_month = (
        date(next_month.year + 1, 1, 1)
        if next_month.month == 12
        else date(next_month.year, next_month.month + 1, 1)
    )
    current_partition = f"bookings_{current_month:%Y_%m}"
    next_partition = f"bookings_{next_month:%Y_%m}"
    with engine.connect() as connection:
        partition_names = set(connection.execute(text(
            "SELECT inhrelid::regclass::text FROM pg_inherits "
            "WHERE inhparent = 'bookings'::regclass"
        )).scalars())
        assert {"bookings_2026_01", "bookings_2026_02", "bookings_default"} <= partition_names
        assert {current_partition, next_partition} <= partition_names
        plan = connection.execute(text(
            "EXPLAIN (ANALYZE, BUFFERS) SELECT * FROM bookings "
            f"WHERE created_at >= TIMESTAMPTZ '{current_month.isoformat()}' "
            f"AND created_at < TIMESTAMPTZ '{next_month.isoformat()}'"
        )).scalars().all()
    plan_text = "\n".join(plan)
    assert current_partition in plan_text
    assert "bookings_2026_01" not in plan_text
    assert next_partition not in plan_text


def test_indexes_cover_trigram_search_and_user_notification_history():
    with engine.connect() as connection:
        indexes = set(connection.execute(text(
            "SELECT indexname FROM pg_indexes WHERE schemaname = 'public'"
        )).scalars())
    assert "ix_tours_title_trgm" in indexes
    assert "ix_notifications_user_created" in indexes
