import json
import logging
import uuid
import pika

from sqlalchemy import select
from app.config import settings
from app.database import SessionLocal
from app.models import Notification, ProcessedEvent, Outbox
from app.messaging import publish_event


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("qazaqtrip.worker")
MAX_EVENT_RETRIES = 3
RETRY_TTL_MS = 5000


def setup(topology_channel):
    topology_channel.exchange_declare(exchange="qazaqtrip.events", exchange_type="topic", durable=True)
    topology_channel.exchange_declare(exchange="qazaqtrip.dlx", exchange_type="topic", durable=True)
    topology_channel.exchange_declare(exchange="qazaqtrip.retry", exchange_type="topic", durable=True)
    topology_channel.queue_declare(queue="notifications.queue", durable=True, arguments={
        "x-dead-letter-exchange": "qazaqtrip.dlx",
    })
    topology_channel.queue_bind(exchange="qazaqtrip.events", queue="notifications.queue",
                                routing_key="booking.*")
    topology_channel.queue_bind(exchange="qazaqtrip.events", queue="notifications.queue",
                                routing_key="payment.*")
    topology_channel.queue_declare(queue="qazaqtrip.notifications.dlq", durable=True)
    topology_channel.queue_bind(exchange="qazaqtrip.dlx", queue="qazaqtrip.notifications.dlq",
                                routing_key="#")
    topology_channel.queue_declare(
        queue="notifications.retry.5s",
        durable=True,
        arguments={
            "x-message-ttl": RETRY_TTL_MS,
            "x-dead-letter-exchange": "qazaqtrip.events",
        },
    )
    topology_channel.queue_bind(exchange="qazaqtrip.retry", queue="notifications.retry.5s",
                                routing_key="booking.*")
    topology_channel.queue_bind(exchange="qazaqtrip.retry", queue="notifications.retry.5s",
                                routing_key="payment.*")


def publish_outbox():
    db = SessionLocal()
    try:
        rows = db.scalars(select(Outbox).where(Outbox.published_at.is_(None)).order_by(Outbox.created_at).limit(100)).all()
        for row in rows:
            event = json.loads(row.payload)
            publish_event(event)
            row.published_at = __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
            db.commit()
    finally:
        db.close()


def consume():
    connection = pika.BlockingConnection(pika.URLParameters(settings.rabbitmq_url))
    channel = connection.channel()
    setup(channel)
    channel.basic_qos(prefetch_count=10)
    channel.confirm_delivery()

    def callback(ch, method, properties, body):
        db = SessionLocal()
        try:
            event = json.loads(body)
            event_id = uuid.UUID(event["event_id"])
            if db.get(ProcessedEvent, event_id):
                ch.basic_ack(delivery_tag=method.delivery_tag)
                return

            payload = event["payload"]
            event_type = event["event_type"]
            message = {
                "booking.created": f"Booking #{payload['booking_id']} created for {payload['seats']} seat(s).",
                "booking.cancelled": f"Booking #{payload['booking_id']} has been cancelled.",
                "payment.completed": f"Payment for booking #{payload['booking_id']} completed.",
                "payment.failed": f"Payment for booking #{payload['booking_id']} failed.",
            }.get(event_type, f"Event {event_type} processed.")
            db.add(Notification(user_id=payload["user_id"], event_type=event_type, message=message, is_read=False))
            db.add(ProcessedEvent(event_id=event_id, event_type=event_type))
            db.commit()
            ch.basic_ack(delivery_tag=method.delivery_tag)
            logger.info("Processed event %s", event_id)
        except Exception as exc:
            db.rollback()
            logger.exception("Notification processing failed: %s", exc)
            retry_count = (properties.headers or {}).get("x-retry-count", 0)
            if retry_count < MAX_EVENT_RETRIES:
                try:
                    headers = dict(properties.headers or {})
                    headers["x-retry-count"] = retry_count + 1
                    ch.basic_publish(
                        exchange="qazaqtrip.retry",
                        routing_key=method.routing_key,
                        body=body,
                        properties=pika.BasicProperties(
                            delivery_mode=2,
                            content_type="application/json",
                            headers=headers,
                        ),
                        mandatory=True,
                    )
                    ch.basic_ack(delivery_tag=method.delivery_tag)
                except pika.exceptions.AMQPError:
                    ch.basic_nack(delivery_tag=method.delivery_tag, requeue=True)
            else:
                ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
        finally:
            db.close()

    channel.basic_consume(queue="notifications.queue", on_message_callback=callback)
    logger.info("Notification consumer started")
    channel.start_consuming()


if __name__ == "__main__":
    consume()
