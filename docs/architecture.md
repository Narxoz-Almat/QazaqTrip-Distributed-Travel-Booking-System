# QazaqTrip Architecture

## System overview

```mermaid
flowchart LR
  Browser[React frontend] -->|HTTP/JSON| API[FastAPI modular monolith]
  API -->|ACID writes| PG[(PostgreSQL primary)]
  PG -->|asynchronous streaming WAL| Replica[(PostgreSQL read replica)]
  API -->|search cache| Redis[(Redis)]
  API -->|publish event| Rabbit[(RabbitMQ exchange)]
  Rabbit -->|topic routing| Notifications[Notification queue]
  Notifications -->|transient failures| Retry[5-second retry queue]
  Retry -->|TTL dead-letter routing| Rabbit
  Notifications --> Consumer[Notification worker]
  Consumer --> PG
  API --> Outbox[(Outbox table)]
  OutboxPublisher[Outbox worker] --> Rabbit
  Consumer -->|retry limit exceeded| DLQ[(Dead-letter queue)]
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

The `notifications.queue` binds `booking.*` and `payment.*`. A consumer failure republishes a persistent retry with an incremented `x-retry-count` to `qazaqtrip.retry`. The durable `notifications.retry.5s` queue waits five seconds and dead-letters the event back to the events exchange. After three retries, rejection enters `qazaqtrip.notifications.dlq` through `qazaqtrip.dlx`. The consumer records `event_id` in `processed_events` before acknowledgement, making duplicate deliveries idempotent.

## PostgreSQL replication

The primary enables `wal_level=replica` and ten WAL senders. `postgres-replica` takes a physical base backup with `pg_basebackup -R` and runs in hot-standby mode. Streaming is asynchronous. API reads are not routed to the replica and automatic failover is not configured. Compose `trust` authentication is for local academic use only.

Verification observed `pg_is_in_recovery() = true` on the standby and `state=streaming`, `sync_state=async` on the primary. A temporary destination inserted on the primary became visible on the standby before the primary row was cleaned up.

## Partitioning and query indexes

The `bookings` table is range-partitioned by `created_at`; migrations create the January and February 2026 partitions, a default partition, and partitions for the migration month and following month. A global booking-idempotency table enforces `(user_id, idempotency_key)` across partitions. PostgreSQL `pg_trgm` GIN supports substring title search; notification history has a `(user_id, created_at DESC)` index.

On the local dataset, the current-month `EXPLAIN (ANALYZE, BUFFERS)` pruned four child partitions and scanned only `bookings_2026_12` (one row, 0.594 ms execution). This demonstrates partition pruning, not production-scale throughput. Future monthly partitions require a new migration.
