# QazaqTrip Defense Demonstration

Target duration: 7-10 minutes.

## 1. Start

```bash
docker compose up --build
docker compose ps
```

Expected: frontend, API, PostgreSQL, Redis and RabbitMQ become healthy; worker containers run.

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

Run a test with a five-seat tour and several simultaneous requests. The implementation locks the tour row and rejects requests that cannot be fulfilled.

Expected: successful seat sum is at most five and `available_seats` never becomes negative.

## 10. Partitioning

```bash
docker compose exec postgres psql -U qazaq -d qazaqtrip \
  -c "SELECT inhrelid::regclass FROM pg_inherits WHERE inhparent='bookings'::regclass;"
docker compose exec postgres psql -U qazaq -d qazaqtrip \
  -c "EXPLAIN SELECT * FROM bookings WHERE created_at >= '2026-02-01' AND created_at < '2026-03-01';"
```

Expected: January, February and default partitions are listed and the plan does not scan irrelevant partitions.

## 11. Health and failure recovery

```bash
curl http://localhost:8000/health
curl http://localhost:8000/ready
docker compose stop redis
curl "http://localhost:8000/api/tours"
docker compose start redis
```

Expected: Redis failure falls back to PostgreSQL. API health remains reachable and `/ready` reports database readiness.

## Replication

Replication is not claimed as implemented by the default Compose stack. The primary has WAL settings prepared, but streaming replica verification has not been run.
