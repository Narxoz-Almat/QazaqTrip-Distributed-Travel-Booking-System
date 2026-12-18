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

**Implementation:** The primary PostgreSQL container enables WAL settings. No primary-replica pair is claimed as working.

**Demonstration:** Reproduce a manual streaming replica only after adding and executing base backup/recovery setup.

**Limitation:** No verified replica or failover is present.

## 6. Partitioning

**Definition:** Partitioning divides a table according to a key to prune irrelevant storage.

**Why important:** Booking history grows and range filtering can reduce scan size.

**Implementation:** The migration creates a range-partitioned `bookings` table with 2026-01 and 2026-02 partitions and a default partition.

**Demonstration:** `EXPLAIN` a February range query and `pg_inherits`.

**Limitation:** Monthly partitions must be created before large future date ranges; automation is documented for operators.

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

**Implementation:** Topic exchange, durable queue, persistent messages, acknowledgements, retry/DLX topology, transaction outbox and processed-event deduplication.

**Demonstration:** Create a booking and inspect the exchange, queue and notification row.

**Limitation:** No automatic DLQ replay UI is included.

## API and failure guarantees

HTTP mutations use database constraints and status codes. RabbitMQ delivery is at-least-once, so consumers identify events by `event_id`. Cache misses and Redis failures return PostgreSQL data. Replication is proposed but not verified.
