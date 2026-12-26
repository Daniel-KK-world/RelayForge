
# RelayForge

**Reliable webhook delivery infrastructure, built from the ground up.**

RelayForge is an asynchronous webhook delivery platform designed to handle event ingestion, endpoint subscriptions, delivery retries, and failure recovery.

Built with **Python, FastAPI, PostgreSQL, and Redis**, the project explores the engineering challenges behind reliable event-driven systems, including transactional outboxes, worker orchestration, idempotency, delivery guarantees, and observability.

> **Status: Core Engine Complete**
>
> The core delivery pipeline is built and verified end-to-end: ingestion → transactional fan-out → outbox relay → worker → HMAC-signed delivery → retries → dead-lettering → lease recovery.
>
> The next phase focuses on delivery visibility, observability, and load/chaos testing.

## System Architecture

The architecture illustrates how RelayForge handles event ingestion, asynchronous processing, webhook delivery, and recovery.

![RelayForge Architecture](docs/diagrams/architecture/RelayForge_docs_relay_forge_architecture.svg)

## Core Engineering Concepts (All Implemented & Verified)

- **Asynchronous Processing:** Event ingestion returns immediately; delivery happens in background workers.
- **Transactional Outbox:** Events, deliveries, and outbox rows are committed in one database transaction, avoiding dual-write inconsistencies.
- **At-Least-Once Delivery:** Honest delivery semantics; consumers can deduplicate using stable event IDs.
- **Worker Leasing:** Atomic conditional claims prevent concurrent double-processing; expired leases are recovered by the reaper.
- **Retry & Dead-Letter Handling:** Exponential backoff with jitter for transient errors; immediate dead-lettering for non-retryable 4xx responses; maximum attempts enforced.
- **Webhook Security:** Outbound requests are signed with HMAC-SHA256 over the timestamp and request body.
- **Idempotency:** Producer-supplied idempotency keys prevent duplicate event creation at the database level.
- **Crash Recovery:** The reaper requeues deliveries abandoned by dead workers.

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
```

### Run the Stack (4 Terminals)

Start each component in a separate terminal.

**Terminal 1: API**

```bash
uvicorn app.main:app --reload
```

**Terminal 2: Outbox relay**

Moves unpublished outbox records from PostgreSQL into Redis.

```bash
python -u -m app.relay
```

**Terminal 3: Delivery worker**

Claims deliveries, signs outgoing requests, performs HTTP delivery, and records attempts.

```bash
python -u -m app.worker --id worker-1
```

**Terminal 4: Lease-expiry reaper**

Recovers deliveries abandoned by workers whose leases have expired.

```bash
python -u -m app.reaper
```

API: `http://localhost:8000`

Swagger documentation: `http://localhost:8000/docs`

## Verify the Pipeline End-to-End

### 1. Register a webhook endpoint

Register an endpoint subscribed to `order.shipped`.

Use your own webhook.site URL or another HTTP endpoint capable of receiving POST requests.

```bash
curl -X POST http://localhost:8000/api/v1/endpoints \
  -H "Authorization: Bearer rf_live_testkey123" \
  -H "Content-Type: application/json" \
  -d '{"url":"https://webhook.site/<your-id>","event_types":["order.shipped"]}'
```

Replace `<your-id>` with your actual webhook.site identifier.

### 2. Send an event

Send an event matching the endpoint subscription.

```bash
curl -X POST http://localhost:8000/api/v1/events \
  -H "Authorization: Bearer rf_live_testkey123" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: test-001" \
  -d '{"type":"order.shipped","payload":{"order_id":"o1","carrier":"DHL"}}'
```

The first request returns `202 Accepted` with `delivery_count: 1`.

Repeating the request with the same idempotency key returns `200 OK` with `Idempotent-Replay: true`, without creating duplicate event or delivery records.

### 3. Inspect the webhook delivery

Within approximately 2 seconds, the worker should deliver a signed POST request to the registered endpoint.

The outgoing request includes the following headers:

```text
RelayForge-Event-Id: <event-uuid>
RelayForge-Delivery-Id: <delivery-uuid>
RelayForge-Attempt: 1
RelayForge-Timestamp: <unix-timestamp>
RelayForge-Signature: t=<timestamp>,v1=<hmac-sha256>
```

These headers provide delivery identification, attempt information, timestamp context, and an HMAC-SHA256 signature for webhook verification.

### 4. Verify Reliability Behaviors

The core delivery engine has been verified against the following scenarios:

| Scenario | Expected Behavior |
| --- | --- |
| Successful HTTP response | `200` → `succeeded` |
| Non-retryable 4xx response | `404/405` → `dead_letter` immediately |
| Transient 5xx response | `503` → retry with exponential backoff and jitter |
| Maximum retry attempts reached | `dead_letter` |
| Worker crash during processing | Expired lease → reaper requeues → worker redelivers |

These scenarios demonstrate the delivery engine's handling of successful delivery, transient failures, permanent failures, and worker crash recovery.

## Project Documentation

Design documentation is developed alongside the implementation.

- System architecture (`docs/system-design/`)
- Delivery lifecycle and state transitions
- Entity relationship model
- API specification
- Architectural decision records (ADRs)
- Trade-offs and design defenses

## Development Roadmap

- [x] Functional and non-functional requirements
- [x] Data entities and schema design
- [x] API specification
- [x] Architecture and workflow diagrams
- [x] Database implementation (Alembic migrations, 7 core tables)
- [x] API key authentication (hashed keys)
- [x] Event ingestion and idempotency (`POST /api/v1/events`)
- [x] Endpoint and subscription management
- [x] Transactional fan-out (event + deliveries + outbox in one transaction)
- [x] Outbox relay (PostgreSQL → Redis ready queue)
- [x] Background delivery workers (atomic claim, HMAC signing, attempt recording)
- [x] Retry classification, exponential backoff, and dead-lettering
- [x] Lease-expiry reaper (worker crash recovery)
- [ ] Delivery visibility and dead-letter replay API
- [ ] Observability (Prometheus metrics, structured logs)
- [ ] Load testing, chaos testing, and measured reliability numbers
- [ ] Dockerfile and full containerized deployment

---

**RelayForge is in active development.** Follow along as the system evolves from design into production-ready infrastructure.
