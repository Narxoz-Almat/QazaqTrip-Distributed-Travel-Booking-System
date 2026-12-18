# QazaqTrip Defense Demonstration

Target duration: 7-10 minutes.

## 1. Start

```bash
docker compose up --build
docker compose ps
```

Expected: frontend, API, PostgreSQL primary and replica, Redis and RabbitMQ start; the database, replica, Redis and RabbitMQ report `healthy`. The API, frontend and workers report `running` (Compose health checks are not configured for those containers).

## 2. Register and log in

Open `http://localhost:5173`, register a test account, then sign in. In Swagger, call `POST /api/auth/register` and `POST /api/auth/login`.

Expected: the API returns HTTP 201 for registration and a bearer token for login.

## 3. Search

Search for “Almaty” or “Canyon” in the interface.

Expected: matching seeded tours appear with prices and available seats.

## 4. Create a booking

Use the UI or:

```bash
curl -X POST http://localhost:8000/api/bookings \
  -H "Authorization: Bearer <TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{"tour_id":1,"seats":1,"idempotency_key":"defense-booking-001"}'
```

Expected: HTTP 201 and an outbox record. Repeating the same key returns the original booking.

## 5. Show transaction and seat changes

In PostgreSQL:

```bash
docker compose exec postgres psql -U qazaq -d qazaqtrip \
  -c "SELECT id,title,available_seats FROM tours;"
docker compose exec postgres psql -U qazaq -d qazaqtrip \
  -c "SELECT id,status,seats,total_price,idempotency_key FROM bookings;"
docker compose exec postgres psql -U qazaq -d qazaqtrip \
  -c "SELECT event_type,published_at FROM outbox;"
```

## 6. RabbitMQ

Open `http://localhost:15672`, inspect the `notifications.queue` and exchange bindings. In the UI, open Notifications.

Expected: a durable queue receives `booking.created`; the notification table gains one row. Re-delivery should not duplicate it.

## 7. Payment

Click Pay in My bookings or call `POST /api/payments` with a new idempotency key.

Expected: payment status is `COMPLETED`, booking status becomes `CONFIRMED`, and a payment notification appears.

## 8. Redis

Call the same tour endpoint twice and inspect Redis:

```bash
curl "http://localhost:8000/api/tours?q=Almaty"
docker compose exec redis redis-cli KEYS "tours:*"
```

Expected: `tour:*` or `tours:*` keys appear and PostgreSQL cache misses become Redis hits.

## 9. Concurrency

Run the real PostgreSQL concurrency case:

```bash
docker compose exec -T -e RUN_POSTGRES_INTEGRATION=1 backend \
  python -m pytest -q -s tests/test_postgres_integration.py::test_concurrent_bookings_never_oversell_five_seats
```

Verified evidence: **5 accepted, 5 rejected; sold=5/5; available=0; partition=bookings_2026_12**. The test sends ten concurrent booking requests to a tour with five seats.

## 10. Partitioning

```bash
docker compose exec postgres psql -U qazaq -d qazaqtrip \
  -c "SELECT inhrelid::regclass FROM pg_inherits WHERE inhparent='bookings'::regclass;"
docker compose exec postgres psql -U qazaq -d qazaqtrip \
  -c "EXPLAIN (ANALYZE, BUFFERS) SELECT * FROM bookings WHERE created_at >= date_trunc('month',now()) AND created_at < date_trunc('month',now()) + interval '1 month';"
```

Expected: January, February, current-month, next-month and default partitions are listed; the plan scans only its matching monthly partition.

After creating a booking, inspect the physical child holding it:

```bash
docker compose exec postgres psql -U qazaq -d qazaqtrip \
  -c "SELECT tableoid::regclass AS partition, count(*) FROM bookings GROUP BY 1;"
```

## 11. Health and failure recovery

```bash
curl http://localhost:8000/health
curl http://localhost:8000/ready
docker compose stop redis
curl "http://localhost:8000/api/tours"
docker compose start redis
```

Expected: Redis failure falls back to PostgreSQL. API health remains reachable and `/ready` reports database readiness.

## Streaming replication

```bash
docker compose exec postgres psql -U qazaq -d qazaqtrip \
  -c "SELECT application_name,state,sync_state FROM pg_stat_replication;"
docker compose exec postgres-replica psql -U qazaq -d qazaqtrip \
  -c "SELECT pg_is_in_recovery();"
```

Expected: `state=streaming`, `sync_state=async`, and `pg_is_in_recovery=true`.

Verify a fresh primary write:

```bash
docker compose exec postgres psql -U qazaq -d qazaqtrip \
  -c "INSERT INTO destinations(name,region,description) VALUES ('Replica Demo','Test','Temporary replication check');"
Start-Sleep -Seconds 2
docker compose exec postgres-replica psql -U qazaq -d qazaqtrip \
  -c "SELECT name FROM destinations WHERE name='Replica Demo';"
docker compose exec postgres psql -U qazaq -d qazaqtrip \
  -c "DELETE FROM destinations WHERE name='Replica Demo';"
```

Primary writes were observed on the replica. The API does not route reads to it and no automatic failover is configured.

## Full verification

```bash
docker compose exec -T -e RUN_POSTGRES_INTEGRATION=1 backend python -m pytest -q -s
```

Verified result: **15 passed, 0 failed, 8 warnings in 28.57 seconds**. This includes actual RabbitMQ event consumption, retry/DLQ, Redis TTL/invalidation/fallback, rollback cases and concurrent seat checks. The recorded duration and count are from this verification run.
