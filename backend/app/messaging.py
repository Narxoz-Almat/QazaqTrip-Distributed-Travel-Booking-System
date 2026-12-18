import json
import logging
import time
import pika

from app.config import settings


logger = logging.getLogger("qazaqtrip.messaging")


def publish_event(event: dict) -> None:
    delay = 0.25
    for attempt in range(5):
        connection = None
        try:
            connection = pika.BlockingConnection(pika.URLParameters(settings.rabbitmq_url))
            channel = connection.channel()
            channel.exchange_declare(exchange="qazaqtrip.events", exchange_type="topic", durable=True)
            channel.confirm_delivery()
            channel.basic_publish(
                exchange="qazaqtrip.events",
                routing_key=event["event_type"],
                body=json.dumps(event, default=str),
                properties=pika.BasicProperties(delivery_mode=2, content_type="application/json"),
                mandatory=True,
            )
            logger.info("Published event %s (%s)", event["event_id"], event["event_type"])
            return
        except pika.exceptions.AMQPError as exc:
            logger.warning("RabbitMQ publish attempt %s failed: %s", attempt + 1, exc)
            time.sleep(delay)
            delay *= 2
        finally:
            if connection and connection.is_open:
                connection.close()
    raise RuntimeError("Could not publish event to RabbitMQ")
