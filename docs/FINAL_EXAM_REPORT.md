# QazaqTrip Final Exam Report

## System summary

QazaqTrip is a FastAPI/PostgreSQL application with Redis caching and RabbitMQ event workers. It uses a modular monolith: independently running workers handle events and outbox publishing, while HTTP routes share a practical application module.

## 1. Foundations of Data-Intensive Applications

**Definition:** Data-intensive systems combine reliable storage, processing, caching and communication, with explicit consistency and failure trade-offs.

**Why important:** Booking requires durable transactions and reliable event delivery.

**Implementation:** PostgreSQL is the system of record, Redis is a cache and RabbitMQ carries asynchronous events. Relevant files: `backend/app/database.py`, `backend/app/main.py`, `backend/app/messaging.py`.

**Demonstration:** Stop Redis and confirm tour requests fall back to PostgreSQL. Stop RabbitMQ and confirm the outbox retains unpublished rows.

**Limitations:** This is a single API process, not a Kubernetes multi-service deployment.

## 2. Data Models and Query Languages

**Definition:** Schema design defines entities, constraints and queryable relations.

**Why important:** It prevents invalid users, bookings and payments.

**Implementation:** SQLAlchemy models and an Alembic migration define users, destinations, tours, bookings, payments, notifications and outbox records.

**Demonstration:** Inspect `/docs` and `\d` tables in PostgreSQL.

**Limitations:** Some product models can be normalized further.

## 3. Storage and Retrieval

**Definition:** Indexes, joins and pagination improve and bound database access.

**Why important:** Tour search is a frequent read workload.

**Implementation:** Indexed tour title, destination, dates, regions and booking fields; joined destination queries; offset pagination.

**Demonstration:** Run `EXPLAIN ANALYZE SELECT ...` against a tour search.

**Limitations:** Offset pagination is sufficient for this academic dataset.

## 4. Encoding and Data Formats

**Definition:** Applications require stable binary or text formats for storage and transfer.

**Why important:** APIs and messages need durable, interoperable representations.

**Implementation:** Pydantic validates JSON HTTP data; RabbitMQ payloads use JSON and ISO-8601 timestamps. SQLAlchemy maps PostgreSQL types.

**Demonstration:** Inspect a booking-created message in RabbitMQ.

**Limitation:** JSON is used rather than a schema registry or Protobuf.

## 5. Replication

**Definition:** Replication maintains copies of database data for availability or read scaling.

**Why important:** A replica can reduce primary read pressure.

**Implementation:** Compose starts a PostgreSQL primary and asynchronous hot standby. `pg_basebackup -R` bootstraps the replica and WAL streaming is visible in `pg_stat_replication`.

**Demonstration:** Insert a temporary destination into `postgres`, wait, and read it from `postgres-replica`. Verification observed `pg_is_in_recovery() = true`, `state = streaming`, `sync_state = async`, and the inserted row on the replica before cleanup. The temporary row was then deleted on the primary.

**Limitations:** API reads still use the primary; no failover manager or synchronous replication is configured. Existing database volumes need the one-time role command in README.

## 6. Partitioning

**Definition:** Partitioning divides a table according to a key to prune irrelevant storage.

**Why important:** Booking history grows and range filtering can reduce scan size.

**Implementation:** `bookings` is range-partitioned by `created_at`. Migrations create the January and February 2026 partitions, a default partition, and partitions for the migration month and following month. Integration tests assert new bookings use the current monthly child.

**Demonstration:** Inspect `pg_inherits` and `tableoid`, then run `EXPLAIN (ANALYZE, BUFFERS)` for the current-month range. The concurrency test stored its bookings in `bookings_2026_12`; the current-month plan removed four child subplans and scanned only `bookings_2026_12`.

**Limitation:** Future partitions need a migration before their date range is reached; otherwise rows land in the default partition.

## 7. Transactions

**Definition:** Transactions provide atomicity, consistency, isolation and durability.

**Why important:** A booking must not oversell seats or create half-persisted state.

**Implementation:** Booking creation selects the tour `FOR UPDATE`, validates and decrements seats, inserts the booking and outbox row, then commits. Database seat constraints provide a second safeguard.

**Demonstration:** Run concurrent booking requests against five seats.

**Limitation:** At-most-once HTTP retry behavior depends on caller idempotency keys.

## 8. Distributed Systems Fundamentals

**Definition:** Distributed components communicate over networks and fail independently.

**Why important:** API, database, cache and queue availability differ.

**Implementation:** Separate containers, health checks, Redis fallback, RabbitMQ retry/backoff, outbox retries and idempotent workers.

**Demonstration:** Stop Redis or RabbitMQ and inspect API behavior.

**Limitation:** No Raft/Paxos implementation is used or claimed.

## 9. Consistency and Consensus

**Definition:** Systems specify which operations are linearizable, atomic or eventually consistent.

**Why important:** Seat state and notifications have different consistency needs.

**Implementation:** Booking and payment database writes are ACID. RabbitMQ notification delivery is at-least-once and event processing is eventually consistent.

**Demonstration:** Repeat event delivery and confirm the notification remains unique.

**Limitation:** PostgreSQL and RabbitMQ do not themselves constitute distributed consensus.

## 10. Event-Driven Architecture

**Definition:** Services communicate through durable events and independent consumers.

**Why important:** Notifications and payment side effects can be retried without coupling into API transactions.

**Implementation:** Topic exchange, durable queue, persistent messages, publisher confirms, acknowledgements, a five-second retry queue with three attempts, DLQ, transactional outbox and processed-event deduplication. Tests publish real events, verify consumption and duplicate suppression, and move an invalid event through retries into the DLQ.

**Demonstration:** Create a booking and inspect the exchange, queue and notification row.

**Limitation:** No automatic DLQ replay UI is included.

## API and failure guarantees

HTTP mutations use database constraints and status codes. Booking idempotency is enforced globally in a separate `(user_id, idempotency_key)` table rather than a partition-local unique constraint. RabbitMQ delivery is at-least-once; consumers identify events by `event_id`. Redis uses a 60-second TTL, invalidates on booking writes and falls back to PostgreSQL on Redis errors. Replica reads may lag.

## Performance and verification evidence

The verified full command was:

```bash
docker compose exec -T -e RUN_POSTGRES_INTEGRATION=1 backend python -m pytest -q -s
```

Result: **15 passed, 0 failed, 8 warnings in 28.57 seconds**. The warnings are dependency deprecations. The suite exercises real PostgreSQL, Redis and RabbitMQ integrations, including API flows, concurrent booking, transaction rollback, cache fallback, event consumption, retry/DLQ and duplicate handling. The concurrent test reported **5 accepted, 5 rejected; sold=5/5; available=0; partition=bookings_2026_12**.

On the small seeded database, the February partition query used an index scan on only `bookings_2026_02` and completed in under 1 ms. The current-month query pruned four child subplans, scanned its one-row `bookings_2026_12` child and completed in 0.594 ms; PostgreSQL reasonably chose a sequential scan for that single row. The `%Almaty%` title query used a sequential scan on five rows (about 0.13 ms); the trigram GIN index exists, but a sequential scan is cheaper at this scale. Recheck plans on representative production-sized data before making broader performance claims.

## Final Exam requirement status

| Requirement | Status | Evidence / remaining scope |
|---|---|---|
| Registration, login, tour, booking, payment and notification tests | Fully implemented | Included in the passing live API integration suite. |
| Concurrent five-seat booking and overbooking protection | Fully implemented | Ten simultaneous requests yielded 5 accepted and 5 rejected; zero seats remained and none went negative. |
| Duplicate requests, idempotency and transactional rollback | Fully implemented | Booking/payment failure and repeat-request cases are covered by tests. |
| RabbitMQ publishing, consumption, retries, DLQ and duplicate-event handling | Fully implemented | Live broker tests cover delivery and three retries before dead-lettering; publisher failure and retry logic also have unit tests. |
| PostgreSQL streaming replication | Fully implemented for asynchronous streaming | Primary-to-replica write visibility and streaming state were verified. Synchronous replication, API read routing and automatic failover are not implemented. |
| Monthly booking partitions and important indexes | Fully implemented for configured ranges | The migration-month and following-month partitions are created and tested. Future ranges require another migration; unpartitioned fallback remains available. |
| Redis TTL, invalidation and unavailable-cache fallback | Fully implemented | Covered in live integration tests. |
| `EXPLAIN ANALYZE` evidence and performance | Partially implemented | Plans were measured and documented on the small local dataset; this is not a production-scale benchmark. |
| Compose health status for every container | Partially implemented | PostgreSQL, replica, Redis and RabbitMQ have passing health checks. API, frontend and worker containers are running but do not define Compose health checks. |

No automatic replica failover/read routing, production-scale load benchmark, or automatic future-partition scheduler is claimed.
