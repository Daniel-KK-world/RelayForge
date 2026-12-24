
# RelayForge

**Reliable webhook delivery infrastructure, built from the ground up.**

RelayForge is an asynchronous webhook delivery platform designed to handle event ingestion, endpoint subscriptions, delivery retries, and failure recovery.

Built with **Python, FastAPI, PostgreSQL, and Redis**, the project explores the engineering challenges behind reliable event-driven systems, including transactional outboxes, worker orchestration, idempotency, delivery guarantees, and observability.

> **Status: In Development**
>
> The core delivery pipeline is live end-to-end: ingestion → fan-out → transactional outbox → relay → worker → signed HTTP delivery, with idempotency, retries, and dead-lettering.
>
> Next up: lease-expiry reaper, replay API, visibility endpoints, and load/chaos tests.

## System Architecture

The architecture illustrates how RelayForge handles event ingestion, asynchronous processing, webhook delivery, and recovery.

![RelayForge Architecture](docs/diagrams/architecture/RelayForge_docs_relay_forge_architecture.svg)

## Core Engineering Concepts

- **Asynchronous Processing:** Separate event ingestion from actual webhook delivery.
- **Transactional Outbox:** Persist events and delivery records reliably before background processing.
- **At-Least-Once Delivery:** Handle retries and potential duplicate delivery attempts.
- **Worker Leasing:** Coordinate workers and recover deliveries from expired leases.
- **Retry & Dead-Letter Handling:** Recover from temporary failures and isolate permanently failed deliveries.
- **Webhook Security:** Sign outgoing requests using HMAC-SHA256.
- **Idempotency:** Prevent duplicate event creation when producers retry requests.
- **Observability:** Monitor queue depth, worker activity, delivery outcomes, and system health.

## Technology Stack

| Component | Technology |
| --- | --- |
| API | Python, FastAPI |
| Database | PostgreSQL |
| Queue | Redis |
| Background Processing | Python Workers |
| Monitoring | Prometheus |

## Getting Started (Local Development)

### Prerequisites

- Docker + Docker Compose
- Python 3.11+

### Setup

```bash
# 1. Start Postgres and Redis
docker compose up -d

# 2. Create a virtualenv and install dependencies
python -m venv myenv
source myenv/bin/activate
# Windows: myenv\Scripts\activate

pip install -r requirements.txt

# 3. Copy environment template
cp .env.example .env

# 4. Run database migrations
alembic upgrade head

# 5. Seed a test producer application
python -m scripts.seed

# 6. Start the API
uvicorn app.main:app --reload
```

The API is now available at `http://localhost:8000`, with Swagger documentation at `http://localhost:8000/docs`.

### Run the Delivery Engine

Open two additional terminals while keeping the API running in the first.

**Terminal 2: Start the outbox relay**

Moves unpublished outbox records from PostgreSQL into Redis.

```bash
python -u -m app.relay
```

**Terminal 3: Start a delivery worker**

Claims deliveries, signs outgoing requests, delivers webhooks, and records delivery attempts.

```bash
python -u -m app.worker --id worker-1
```

### Verify Ingestion and Delivery End-to-End

#### 1. Register a webhook endpoint

Register an endpoint subscribed to `order.shipped`.

Use your own webhook.site URL or another HTTP endpoint capable of receiving POST requests.

```bash
curl -X POST http://localhost:8000/api/v1/endpoints \
  -H "Authorization: Bearer rf_live_testkey123" \
  -H "Content-Type: application/json" \
  -d '{"url":"https://webhook.site/<your-id>","event_types":["order.shipped"]}'
```

Replace `<your-id>` with your actual webhook.site identifier.

#### 2. Send an event

Send an event matching the endpoint subscription.

```bash
curl -X POST http://localhost:8000/api/v1/events \
  -H "Authorization: Bearer rf_live_testkey123" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: test-key-001" \
  -d '{"type":"order.shipped","payload":{"order_id":"o1","carrier":"DHL"}}'
```

The first request returns `202 Accepted` with `delivery_count: 1`, indicating that a delivery record was created for the subscribed endpoint.

Repeating the request with the same idempotency key returns `200 OK` with `Idempotent-Replay: true` and the same `delivery_count`, without creating duplicate event or delivery records.

#### 3. Inspect the webhook delivery

Within approximately 2 seconds, the worker should POST the event to your registered endpoint.

The outgoing request includes the following signed headers:

```text
RelayForge-Event-Id: <event-uuid>
RelayForge-Delivery-Id: <delivery-uuid>
RelayForge-Attempt: 1
RelayForge-Timestamp: <unix-timestamp>
RelayForge-Signature: t=<unix-timestamp>,v1=<hmac-sha256>
```

These headers provide delivery identification, attempt information, timestamp context, and an HMAC-SHA256 signature for webhook verification.

#### 4. Verify delivery state

Inspect the latest delivery records in PostgreSQL.

```bash
docker exec -it relayforge-postgres-1 psql -U relayforge -d relayforge \
  -c "SELECT status, attempt_count, last_status_code FROM deliveries ORDER BY id DESC LIMIT 5;"
```

Expected results:

- `succeeded | 1 | 200` — successful delivery to a healthy endpoint.
- `dead_letter | 1 | <4xx>` — a non-retryable HTTP failure.

## Project Documentation

Design documentation is developed alongside the implementation.

- System architecture (`docs/system-design/`)
- Delivery lifecycle and state transitions
- Entity relationship model
- API specification
- Architectural decision records (ADRs)
- Trade-offs and design defenses

## Development Roadmap

- [x] Functional requirements
- [x] Non-functional requirements
- [x] Data entities and schema design
- [x] API specification
- [x] Architecture and workflow diagrams
- [x] Database implementation (Alembic migrations, 7 core tables)
- [x] API key authentication (hashed keys)
- [x] Event ingestion and idempotency (`POST /api/v1/events`)
- [x] Endpoint and subscription management (`POST/GET/DELETE /api/v1/endpoints`)
- [x] Transactional fan-out (event + deliveries + outbox in one transaction)
- [x] Outbox relay (PostgreSQL outbox → Redis ready queue)
- [x] Background delivery workers (atomic claim, HMAC signing, attempt recording)
- [x] Retry classification and dead-lettering
- [ ] Lease-expiry reaper (worker crash recovery)
- [ ] Dead-letter replay API and delivery visibility endpoints
- [ ] Observability (Prometheus metrics, structured logs)
- [ ] Load testing, chaos testing, and measured reliability numbers
- [ ] Dockerfile and full containerized deployment

---

**RelayForge is a work in progress.** Follow along as the design evolves into a working webhook delivery platform.
