# QazaqTrip Architecture

## System overview

```mermaid
flowchart LR
  Browser[React frontend] -->|HTTP/JSON| API[FastAPI modular monolith]
  API -->|ACID writes| PG[(PostgreSQL primary)]
  API -->|search cache| Redis[(Redis)]
  API -->|publish event| Rabbit[(RabbitMQ exchange)]
  Rabbit -->|topic routing| Notifications[Notification queue]
  Notifications --> Consumer[Notification worker]
  Consumer --> PG
  API --> Outbox[(Outbox table)]
  OutboxPublisher[Outbox worker] --> Rabbit
  Consumer --> DLQ[(Dead-letter queue)]
```

## Modules

- User: registration, login, bcrypt password hashing and JWT validation
- Tour: destinations, filtering, pagination and Redis caching
- Booking: `SELECT FOR UPDATE`, seat validation, idempotency and outbox events
- Payment: idempotency, success/failure simulation and payment events
- Notification: RabbitMQ consumer, processed-event table and notification history

## Booking transaction

```mermaid
sequenceDiagram
  participant U as User
  participant API as FastAPI
  participant DB as PostgreSQL
  participant Out as Outbox
  participant MQ as RabbitMQ
  participant W as Worker
  participant N as Notifications

  U->>API: POST /api/bookings
  API->>DB: BEGIN
  API->>DB: SELECT tour FOR UPDATE
  API->>DB: validate seats and decrement
  API->>DB: insert booking
  API->>Out: insert booking.created event
  API->>DB: COMMIT
  API->>MQ: publish event
  MQ->>W: deliver booking.created
  W->>DB: deduplicate event_id and insert notification
  W->>N: store notification
```

## Payment sequence

```mermaid
sequenceDiagram
  participant U as User
  participant API as FastAPI
  participant DB as PostgreSQL
  participant MQ as RabbitMQ
  participant W as Notification worker

  U->>API: POST /api/payments
  API->>DB: find booking and check ownership
  API->>DB: insert payment/idempotency record
  API->>DB: update booking status and outbox
  API->>DB: COMMIT
  API->>MQ: publish payment.completed or payment.failed
  MQ->>W: deliver event
  W->>DB: deduplicate and insert notification
```

## Event topology

The `qazaqtrip.events` topic exchange carries:

- `booking.created`
- `booking.cancelled`
- `payment.completed`
- `payment.failed`

The `notifications.queue` binds `booking.*` and `payment.*`. Processing failures are rejected without requeue and enter `qazaqtrip.notifications.dlq` through `qazaqtrip.dlx`. The consumer stores `event_id` in `processed_events` before acknowledgement, making duplicate delivery at least once.
