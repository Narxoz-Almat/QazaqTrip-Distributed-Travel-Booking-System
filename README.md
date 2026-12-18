# QazaqTrip Distributed Travel Booking System

QazaqTrip is a distributed, data-intensive travel booking application for tours across Kazakhstan.

## Features

- User registration, login and JWT authentication
- Destination and tour browsing, search, filtering and pagination
- Redis-cached tour responses with database fallback
- PostgreSQL transactions and row locking for overbooking protection
- Idempotent booking and payment requests
- RabbitMQ event processing, durable queues and a dead-letter queue
- Transactional outbox publishing
- Booking cancellation, simulated payments and notifications
- React/TypeScript travel interface

## Architecture

The repository uses a modular monolith: one FastAPI application contains the user, tour, booking, payment and notification modules, while the notification consumer and outbox publisher run as independent worker containers. This is a practical service-oriented boundary that avoids inventing unreliable network calls between processes.

See [architecture](docs/architecture.md), [the final exam report](docs/FINAL_EXAM_REPORT.md), and [the defense guide](docs/DEMO_GUIDE.md).

## Technology

- Python 3.12+, FastAPI, SQLAlchemy 2, Pydantic, Alembic
- PostgreSQL 16
- Redis 7
- RabbitMQ 3
- React 18, TypeScript, Vite
- Docker Compose
- Pytest and HTTPX

## Quick start

```bash
docker compose up --build
```

Services:

- Frontend: http://localhost:5173
- API/Swagger: http://localhost:8000/docs
- RabbitMQ management: http://localhost:15672 (`qazaqtrip/qazaqtrip`)
- PostgreSQL primary: `localhost:5432`
- PostgreSQL streaming read replica: `localhost:5433` (read-only)
- API health: http://localhost:8000/health

Compose uses local-only `trust` authentication. Do not expose these ports outside a trusted workstation or use this configuration in production.

## Database commands

The backend container runs migrations and seed data on startup:

```bash
docker compose exec backend alembic upgrade head
docker compose exec backend python seed.py
docker compose exec postgres psql -U qazaq -d qazaqtrip -c "\d bookings"
```

For an existing `postgres_data` volume created before the replica was introduced, create its role once:

```bash
docker compose exec postgres psql -U qazaq -d qazaqtrip -c "CREATE ROLE replicator WITH REPLICATION LOGIN;"
docker compose up -d postgres-replica
```

Fresh volumes create the role through `postgres/init/01-replication-user.sql`.

## Tests

```bash
docker compose exec -T -e RUN_POSTGRES_INTEGRATION=1 backend python -m pytest -q -s
```

This runs unit tests and the live PostgreSQL, Redis and RabbitMQ suite, including concurrent booking requests and retry/DLQ delivery. Live integration tests are skipped unless the flag is set. Final verification result: **15 passed, 0 failed, 8 dependency-deprecation warnings in 28.57 seconds**.

## API

- `POST /api/auth/register`
- `POST /api/auth/login`
- `GET /api/auth/me`
- `GET /api/tours`
- `GET /api/tours/{id}`
- `POST /api/tours`
- `GET /api/destinations`
- `POST /api/bookings`
- `GET /api/bookings`
- `GET /api/bookings/{id}`
- `POST /api/bookings/{id}/cancel`
- `POST /api/payments`
- `GET /api/payments/{id}`
- `GET /api/notifications`
- `PATCH /api/notifications/{id}/read`
- `GET /health`
- `GET /ready`

## Team

- Add team member names and contributions here.

## Known limitations

- Streaming replication is asynchronous and verified in the local Compose stack. API reads still use the primary; replica routing and automatic failover are not implemented.
- RabbitMQ delivery is at-least-once; consumers must continue to tolerate duplicate event IDs.
- PostgreSQL `trust` authentication is local-demo-only.
- Monthly booking partitions are created for the migration month and following month, plus the original January/February demonstration partitions. New future partitions require a later migration.
- Compose health checks cover PostgreSQL, the replica, Redis and RabbitMQ; the API, frontend and worker containers have no Compose health checks.
