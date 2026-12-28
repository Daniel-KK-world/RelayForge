
# RelayForge

**Reliable webhook delivery infrastructure, built from the ground up.**

RelayForge is an asynchronous webhook delivery platform designed to handle event ingestion, endpoint subscriptions, delivery retries, and failure recovery.

Built with **Python, FastAPI, PostgreSQL, and Redis**, the project explores the engineering challenges behind reliable event-driven systems, including transactional outboxes, worker orchestration, idempotency, delivery guarantees, and observability.

> **Status: Complete**
>
> The delivery pipeline is built, containerized, and measured end-to-end:
>
> Ingestion → Transactional Fan-out → Outbox Relay → Worker → HMAC-Signed Delivery → Retries → Dead-Lettering → Lease Recovery → Replay → Live Metrics.
>
> Load-tested and chaos-tested, with measured results below.

## System Architecture

The architecture illustrates how RelayForge handles event ingestion, asynchronous processing, webhook delivery, and recovery.

![RelayForge Architecture](docs/diagrams/architecture/RelayForge_docs_relay_forge_architecture.svg)

## Core Engineering Concepts

All capabilities below are implemented and verified.

- **Asynchronous Processing:** Event ingestion returns immediately; delivery happens in background workers.
- **Transactional Outbox:** Events, deliveries, and outbox rows are committed in one database transaction, avoiding the dual-write problem.
- **At-Least-Once Delivery:** Honest delivery semantics; consumers deduplicate using stable event IDs.
- **Worker Leasing:** Atomic conditional claims prevent concurrent processing of the same active delivery; expired leases are requeued by the reaper.
- **Retry & Dead-Letter Handling:** Exponential backoff with jitter for transient errors, immediate dead-lettering for non-retryable 4xx responses, and enforced maximum attempts.
- **Webhook Security:** Outbound requests are signed with HMAC-SHA256 over the timestamp and request body.
- **Idempotency:** Producer-supplied idempotency keys prevent duplicate event creation at the database level.
- **Crash Recovery:** The reaper recovers and requeues deliveries abandoned by dead workers.
- **Delivery Visibility & Replay:** Inspect delivery state and full attempt history, and manually replay dead-lettered deliveries.
- **Observability:** Prometheus `/metrics` endpoint exposes live delivery and queue state.

## Technology Stack

| Component | Technology |
|---|---|
| API | Python, FastAPI |
| Database | PostgreSQL |
| Queue | Redis |
| Background Processing | Python Workers |
| Monitoring | Prometheus (`/metrics`) |
| Deployment | Docker, Docker Compose |

## Quick Start (Docker Compose)

The entire stack — PostgreSQL, Redis, API, outbox relay, delivery workers, and reaper — starts with one command.

### 1. Start the Stack

```bash
docker compose up --build -d
```

### 2. Check Service Status

```bash
docker compose ps
```

### 3. Seed a Test Producer Application

```bash
docker compose exec api python -m scripts.seed
```

The API is available at:

- **API:** `http://127.0.0.1:8000`
- **Swagger Documentation:** `http://127.0.0.1:8000/docs`

**Windows note:** Use `127.0.0.1` rather than `localhost` if Docker Desktop encounters IPv6 localhost resolution or port-forwarding issues.

## Horizontal Worker Scaling

RelayForge supports running multiple delivery workers against the same Redis queue.

Scale to four workers:

```bash
docker compose up -d --scale worker=4
```

The workers compete for pending deliveries. Atomic conditional database updates ensure that concurrent workers cannot claim the same active delivery.

## Verify the Pipeline

### 1. Register a Webhook Endpoint

Replace `<your-id>` with your unique Webhook.site identifier.

```bash
curl -X POST http://127.0.0.1:8000/api/v1/endpoints \
  -H "Authorization: Bearer rf_live_testkey123" \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://webhook.site/<your-id>",
    "event_types": ["order.shipped"]
  }'
```

### 2. Send an Event

```bash
curl -X POST http://127.0.0.1:8000/api/v1/events \
  -H "Authorization: Bearer rf_live_testkey123" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: test-001" \
  -d '{
    "type": "order.shipped",
    "payload": {
      "order_id": "o1",
      "carrier": "DHL"
    }
  }'
```

The first request returns `202 Accepted` with `delivery_count: 1`.

Submitting the same request with the same idempotency key returns `200 OK` with:

```http
Idempotent-Replay: true
```

The duplicate request returns the same delivery count without creating duplicate event or delivery records.

### 3. Verify Webhook Delivery

Within approximately two seconds, the worker delivers a signed POST request to the registered endpoint.

The outgoing request includes:

| Header | Purpose |
|---|---|
| `RelayForge-Event-Id` | Identifies the originating event |
| `RelayForge-Delivery-Id` | Identifies the delivery |
| `RelayForge-Attempt` | Current delivery attempt number |
| `RelayForge-Timestamp` | Timestamp used for request signing |
| `RelayForge-Signature` | HMAC-SHA256 signature |

The signature follows this format:

```text
t=<timestamp>,v1=<hmac>
```

See [Verifying webhook signatures](docs/webhook-verification.md) for examples in Python, Node.js and Go.

## Delivery Visibility & Replay

### Inspect Delivery Status

```bash
curl http://127.0.0.1:8000/api/v1/deliveries/<delivery_id> \
  -H "Authorization: Bearer rf_live_testkey123"
```

### Inspect Full Attempt History

Returns the delivery's attempt history, including status codes, duration, error classification, and response snippets.

```bash
curl http://127.0.0.1:8000/api/v1/deliveries/<delivery_id>/attempts \
  -H "Authorization: Bearer rf_live_testkey123"
```

### Replay a Dead-Lettered Delivery

```bash
curl -X POST http://127.0.0.1:8000/api/v1/dead-letters/<delivery_id>/replay \
  -H "Authorization: Bearer rf_live_testkey123"
```

Replay preserves the delivery's attempt history and respects the existing database uniqueness constraints.

## Observability

RelayForge exposes Prometheus-format metrics through:

```bash
curl http://127.0.0.1:8000/metrics
```

The endpoint exposes live gauges for:

- Deliveries grouped by status.
- Attempts grouped by outcome.
- Total events ingested.
- Redis ready-queue depth.

Metrics are computed from PostgreSQL and Redis at scrape time.

## Local Development

Docker Compose can also run only PostgreSQL and Redis while the Python application processes run directly on the host.

### 1. Start Infrastructure Services

```bash
docker compose up -d postgres redis
```

### 2. Create a Virtual Environment and Install Dependencies

```bash
python -m venv myenv

# Linux/macOS
source myenv/bin/activate

# Windows
myenv\Scripts\activate

pip install -r requirements.txt
```

### 3. Configure Environment Variables

```bash
cp .env.example .env
```

### 4. Run Database Migrations and Seed Data

```bash
alembic upgrade head
python -m scripts.seed
```

### 5. Start the Application Processes

Open four separate terminals, activate the virtual environment in each, and run:

**API**

```bash
uvicorn app.main:app --reload
```

**Outbox Relay**

```bash
python -u -m app.relay
```

**Delivery Worker**

```bash
python -u -m app.worker --id worker-1
```

**Reaper**

```bash
python -u -m app.reaper
```

## Reliability Behaviors Verified

| Scenario | Expected Behavior | Verified Result |
|---|---|---|
| Successful delivery | HTTP 200 | `succeeded` |
| Non-retryable 4xx | HTTP 404/405 | Immediate `dead_letter` |
| Transient 5xx | HTTP 503 | Exponential backoff with jitter |
| Maximum attempts reached | Repeated transient failures | `dead_letter` |
| Worker crash | Lease expires | Reaper requeues delivery |
| Manual replay | Dead-lettered delivery replayed | New delivery attempt |
| Delivery inspection | Query delivery and attempts | API returns status and audit history |
| Metrics collection | Prometheus scrape | Live metrics exposed at `/metrics` |
| Horizontal scaling | Four workers share one queue | Atomic claims prevent double-claiming |

## Measured Performance

Benchmarked on **Windows + Docker Desktop (WSL2)** using a local webhook receiver returning HTTP 200.

### Throughput and Latency

**Test configuration:** 1,000 events, concurrency of 50.

| Workers | Ingest/sec | Delivery/sec | p50 | p95 | p99 |
|---:|---:|---:|---:|---:|---:|
| 1 | 25.6 | 13.0 | 30.1 s | 37.8 s | 38.4 s |
| 4 | 20.2 | 17.8 | 7.6 s | 9.1 s | 9.2 s |

In this benchmark, increasing the worker count improved delivery throughput while substantially reducing delivery latency.

Ingestion throughput remained bounded by PostgreSQL's `synchronous_commit=on` fsync latency on WSL2, measured at approximately 39 ms per commit.

Adding workers does not increase ingestion throughput because ingestion is constrained by database commit latency. Instead, additional workers drain the delivery queue faster.

### Crash Recovery (Chaos Test)

**Test configuration:**

- 100 events ingested.
- All workers terminated with `SIGKILL` mid-flight.
- Worker lease TTL: 60 seconds.
- Reaper polling interval: 10 seconds.

**Result:**

- Recovery time: **69.5 seconds**
- Deliveries successfully recovered: **100/100**

The recovery time is consistent with the configured lease expiration and reaper polling interval.

## Project Documentation

Detailed engineering documentation is available under `docs/system-design/`, including:

- System architecture
- Delivery lifecycle and state transitions
- Entity relationship model
- API specification
- Architectural Decision Records (ADRs)
- Design trade-offs and engineering decisions

## Development Roadmap

### Completed

- [x] Functional and non-functional requirements
- [x] Data entities and schema design
- [x] API specification
- [x] Architecture and workflow diagrams
- [x] Database implementation (Alembic migrations, 7 core tables)
- [x] API key authentication with hashed keys
- [x] Event ingestion and idempotency (`POST /api/v1/events`)
- [x] Endpoint and subscription management
- [x] Transactional fan-out (event, deliveries, and outbox in one transaction)
- [x] Outbox relay (PostgreSQL → Redis ready queue)
- [x] Background delivery workers (atomic claims, HMAC signing, attempt recording)
- [x] Retry classification, exponential backoff, and dead-lettering
- [x] Lease-expiry reaper (worker crash recovery)
- [x] Delivery visibility and dead-letter replay API
- [x] Observability (`/metrics` with live Prometheus gauges)
- [x] Dockerfile and full containerized deployment
- [x] Load testing and measured throughput/latency
- [x] Chaos testing and measured crash-recovery time

---

**RelayForge is complete. Every design claim is implemented and measured.**
