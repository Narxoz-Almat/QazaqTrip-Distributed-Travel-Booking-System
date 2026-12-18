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
- API health: http://localhost:8000/health

Copy `.env.example` to `.env` and replace development values when exposing the system beyond local use.

## Database commands

The backend container runs migrations and seed data on startup:

```bash
docker compose exec backend alembic upgrade head
docker compose exec backend python seed.py
docker compose exec postgres psql -U qazaq -d qazaqtrip -c "\d bookings"
```

## Tests

```bash
cd backend
$env:DATABASE_URL="sqlite+pysqlite:///:memory:"
../.venv/Scripts/python.exe -m pytest -q
```

Additional integration tests require the Docker Compose stack.

```bash
docker compose exec backend pytest -q
```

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

- Streaming replication is not enabled in the default Compose stack. PostgreSQL WAL settings are present, but a primary-replica pair has not been executed or verified in this environment.
- RabbitMQ delivery is at-least-once; consumers must continue to tolerate duplicate event IDs.
- Redis cache entries are eventually invalidated after writes using key patterns.
