import json
import uuid

import pika

from app import worker


class FakeDatabase:
    def __init__(self, fail_commits=0):
        self.fail_commits = fail_commits
        self.added = []
        self.rolled_back = False
        self.closed = False

    def get(self, _model, _key):
        return None

    def add(self, value):
        self.added.append(value)

    def commit(self):
        if self.fail_commits:
            self.fail_commits -= 1
            raise RuntimeError("injected first-attempt failure")

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = True


class FakeChannel:
    def __init__(self):
        self.published = []
        self.acks = []
        self.nacks = []

    def basic_publish(self, **kwargs):
        self.published.append(kwargs)
        return True

    def basic_ack(self, **kwargs):
        self.acks.append(kwargs)

    def basic_nack(self, **kwargs):
        self.nacks.append(kwargs)


def test_consumer_failure_routes_to_retry_queue_and_acknowledges(monkeypatch):
    database = FakeDatabase(fail_commits=1)
    monkeypatch.setattr(worker, "SessionLocal", lambda: database)
    channel = FakeChannel()
    body = json.dumps({
        "event_id": str(uuid.uuid4()),
        "event_type": "booking.created",
        "payload": {"booking_id": 1, "user_id": 1, "tour_id": 1, "seats": 1},
    }).encode()
    method = type("Method", (), {"delivery_tag": 19, "routing_key": "booking.created"})()
    properties = pika.BasicProperties(content_type="application/json")
    callback = _get_consumer_callback(monkeypatch, channel)

    callback(channel, method, properties, body)

    assert channel.published[0]["exchange"] == "qazaqtrip.retry"
    assert channel.published[0]["properties"].headers["x-retry-count"] == 1
    assert channel.acks == [{"delivery_tag": 19}]
    assert channel.nacks == []
    assert database.rolled_back and database.closed


def _get_consumer_callback(monkeypatch, channel):
    class FakeConnection:
        def __init__(self):
            self.channel_instance = channel

        def channel(self):
            return self.channel_instance

    monkeypatch.setattr(worker.pika, "BlockingConnection", lambda *_args: FakeConnection())
    monkeypatch.setattr(worker, "setup", lambda _channel: None)
    monkeypatch.setattr(worker, "MAX_EVENT_RETRIES", 3)
    monkeypatch.setattr(worker, "consume", worker.consume)
    # Capture the callback by replacing start_consuming after consume registers it.
    registered = {}

    def basic_consume(*, queue, on_message_callback):
        registered["callback"] = on_message_callback

    channel.basic_qos = lambda **_kwargs: None
    channel.confirm_delivery = lambda: None
    channel.basic_consume = basic_consume
    channel.start_consuming = lambda: None
    worker.consume()
    return registered["callback"]


def test_consumer_exhausted_retries_dead_letters(monkeypatch):
    database = FakeDatabase(fail_commits=5)
    monkeypatch.setattr(worker, "SessionLocal", lambda: database)
    channel = FakeChannel()
    callback = _get_consumer_callback(monkeypatch, channel)
    method = type("Method", (), {"delivery_tag": 20, "routing_key": "payment.failed"})()
    properties = pika.BasicProperties(
        content_type="application/json",
        headers={"x-retry-count": worker.MAX_EVENT_RETRIES},
    )
    body = json.dumps({
        "event_id": str(uuid.uuid4()),
        "event_type": "payment.failed",
        "payload": {"booking_id": 2, "user_id": 2, "amount": "10", "status": "FAILED"},
    }).encode()

    callback(channel, method, properties, body)

    assert channel.published == []
    assert channel.nacks == [{"delivery_tag": 20, "requeue": False}]
