# RelayForge

**Reliable webhook delivery infrastructure, built from the ground up.**

RelayForge is an asynchronous webhook delivery platform designed to handle event ingestion, endpoint subscriptions, delivery retries, and failure recovery.

Built with **Python, FastAPI, PostgreSQL, and Redis**, the project explores the engineering challenges behind reliable event-driven systems, including transactional outboxes, worker orchestration, idempotency, delivery guarantees, and observability.

> **Status: Complete**
>
> The delivery pipeline is built, containerized, and measured end-to-end:
>
> ingestion → transactional fan-out → outbox relay → worker → HMAC-signed delivery → retries → dead-lettering → lease recovery → replay → live metrics.
>
> Security-hardened against SSRF. Load-tested and chaos-tested with numbers below.

## System Architecture

The architecture illustrates how RelayForge handles event ingestion, asynchronous processing, webhook delivery, and recovery.

![RelayForge Architecture](docs/diagrams/architecture/RelayForge_docs_relay_forge_architecture.svg)

## Core Engineering Concepts (All Implemented & Verified)

- **Asynchronous Processing:** Event ingestion returns immediately; delivery happens in background workers.
- **Transactional Outbox:** Events, deliveries, and outbox rows are committed in one DB transaction, eliminating the database/queue dual-write problem.
- **At-Least-Once Delivery:** Honest delivery semantics; consumers deduplicate using stable event IDs.
- **Worker Leasing:** Atomic conditional claims prevent double-processing; expired leases are requeued by the reaper.
- **Retry & Dead-Letter Handling:** Exponential backoff with jitter for transient errors; immediate dead-lettering for non-retryable 4xx responses; maximum attempts enforced.
- **Webhook Security:** Outbound requests signed with HMAC-SHA256 over the timestamp and request body.
- **Idempotency:** Producer-supplied idempotency keys prevent duplicate event creation at the database level.
- **Crash Recovery:** The reaper requeues deliveries abandoned by dead workers.
- **Delivery Visibility & Replay:** Inspect delivery state, full attempt history, and manually replay dead-lettered deliveries.
- **SSRF Protection:** URL scheme allow-list (`http`/`https`) plus private, loopback, link-local, reserved, and multicast IP rejection at both endpoint creation and delivery time. Development environments can opt out using `ALLOW_LOCAL_URLS`.
- **Observability:** Prometheus `/metrics` endpoint exposing live delivery and queue state.

## Technology Stack

| Component             | Technology              |
| --------------------- | ----------------------- |
| API                   | Python, FastAPI         |
| Database              | PostgreSQL              |
| Queue                 | Redis                   |
| Background Processing | Python Workers          |
| Monitoring            | Prometheus (`/metrics`) |
| Deployment            | Docker, Docker Compose  |

## Quick Start (Docker Compose)

The whole stack — PostgreSQL, Redis, API, relay, worker, and reaper — comes up with one command.

### 1. Start the Stack

    docker compose up --build -d

### 2. Check All Six Services

    docker compose ps

### 3. Seed a Test Producer Application

This creates an application and prints a randomly generated API key once.

    docker compose exec api python -m scripts.seed

Copy the printed key. You will need it for the requests below.

The API is available at:

- API: `http://127.0.0.1:8000`
- Swagger documentation: `http://127.0.0.1:8000/docs`

### Notes for Local Development

- On Windows, use `127.0.0.1` rather than `localhost`. `localhost` may resolve to IPv6 first, which Docker Desktop's port forwarding may not handle.
- The Compose file binds all published ports to `127.0.0.1` by default, so the stack is not reachable from the LAN.
- `.env` sets `ALLOW_LOCAL_URLS=true` so local endpoints, such as `host.docker.internal`, work. Set it to `false` in production to enforce private-IP blocking.

### 4. Scale Workers

    docker compose up -d --scale worker=4

Four workers compete for deliveries from the same Redis queue. Claims are atomic conditional updates in PostgreSQL, so no two workers can claim the same delivery simultaneously.

## Verify the Pipeline Works

### 1. Register an Endpoint Subscribed to `order.shipped`

    curl -X POST http://127.0.0.1:8000/api/v1/endpoints \
      -H "Authorization: Bearer <API_KEY_FROM_SEED>" \
      -H "Content-Type: application/json" \
      -d '{"url":"https://webhook.site/<your-id>","event_types":["order.shipped"]}'

### 2. Send an Event

    curl -X POST http://127.0.0.1:8000/api/v1/events \
      -H "Authorization: Bearer <API_KEY_FROM_SEED>" \
      -H "Content-Type: application/json" \
      -H "Idempotency-Key: test-001" \
      -d '{"type":"order.shipped","payload":{"order_id":"o1","carrier":"DHL"}}'

The first call returns `202 Accepted` with `delivery_count: 1`.

A duplicate request using the same idempotency key returns `200 OK` with `Idempotent-Replay: true` and the same delivery count.

Within approximately two seconds, the worker delivers a signed POST request to the registered endpoint.

The outgoing request includes:

| Header                   | Purpose                            |
| ------------------------ | ---------------------------------- |
| `RelayForge-Event-Id`    | Identifies the originating event   |
| `RelayForge-Delivery-Id` | Identifies the delivery            |
| `RelayForge-Attempt`     | Current delivery attempt number    |
| `RelayForge-Timestamp`   | Timestamp used for request signing |
| `RelayForge-Signature`   | HMAC-SHA256 signature              |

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

### Full Attempt History

Returns status code, duration, error class, and response snippet.

    curl http://127.0.0.1:8000/api/v1/deliveries/<delivery_id>/attempts \
      -H "Authorization: Bearer <API_KEY_FROM_SEED>"

### Replay a Dead-Lettered Delivery

    curl -X POST http://127.0.0.1:8000/api/v1/dead-letters/<delivery_id>/replay \
      -H "Authorization: Bearer <API_KEY_FROM_SEED>"

## Metrics

    curl http://127.0.0.1:8000/metrics

Exposes Prometheus-format gauges:

- Deliveries by status
- Attempts by outcome
- Total events ingested
- Redis ready-queue depth

Metrics are computed live from PostgreSQL and Redis on each scrape.

## Local Development (Without Docker for App Processes)

PostgreSQL and Redis still run in Docker; the Python application processes run on the host.

### 1. Start PostgreSQL and Redis

    docker compose up -d postgres redis

### 2. Create a Virtual Environment and Install Dependencies

    python -m venv myenv

    # Linux/macOS
    source myenv/bin/activate

    # Windows PowerShell
    myenv\Scripts\Activate.ps1

    pip install -r requirements.txt

### 3. Configure the Environment

    cp .env.example .env

### 4. Run Migrations and Seed the Database

    alembic upgrade head
    python -m scripts.seed

### 5. Start the Application Processes

Run each process in a separate terminal.

API:

    uvicorn app.main:app --reload

Outbox relay:

    python -u -m app.relay

Background worker:

    python -u -m app.worker --id worker-1

Lease-expiry reaper:

    python -u -m app.reaper

## Reliability Behaviors Verified

| Scenario           | Expected Behavior                                                                                        |
| ------------------ | -------------------------------------------------------------------------------------------------------- |
| Happy path         | HTTP 200 → `succeeded`                                                                                   |
| Non-retryable 4xx  | HTTP 404/405 → immediate `dead_letter`                                                                   |
| Transient 5xx      | HTTP 503 → exponential backoff with jitter → dead-letter after maximum attempts                          |
| Crash recovery     | Expired lease → reaper requeues delivery → worker redelivers                                             |
| Manual replay      | Dead-letter → replay → re-attempted, with attempt history preserved and uniqueness constraints respected |
| SSRF protection    | Metadata, loopback, and private IPs rejected at endpoint creation and before delivery                    |
| Visibility         | Delivery status and full attempt audit log available through the API                                     |
| Metrics            | Live Prometheus exposition through `/metrics`                                                            |
| Horizontal scaling | Four workers compete for the same queue without double-claiming                                          |

## Measured Performance

Benchmarked on Windows + Docker Desktop (WSL2), using a local receiver returning HTTP 200.

### Throughput and Latency

Test configuration: 1,000 events, concurrency 50.

| Workers | Ingest/sec | Delivery/sec |    p50 |    p95 |    p99 |
| ------: | ---------: | -----------: | -----: | -----: | -----: |
|       1 |       25.6 |         13.0 | 30.1 s | 37.8 s | 38.4 s |
|       4 |       20.2 |         17.8 |  7.6 s |  9.1 s |  9.2 s |

Ingest throughput is bounded by PostgreSQL `synchronous_commit=on` fsync latency on WSL2 (approximately 39 ms per commit).

Adding workers does not increase ingestion throughput. Instead, additional workers drain the delivery queue faster, substantially reducing delivery latency.

With four workers:

- Delivery throughput increased from 13.0 to 17.8 deliveries/sec.
- p95 delivery latency decreased from 37.8 seconds to 9.1 seconds.

### Crash Recovery (Chaos Test)

Test configuration:

- 100 events ingested.
- All workers terminated with `SIGKILL` while processing deliveries.
- Recovery time: 69.5 seconds.
- Recovery mechanism: 60-second lease TTL + 10-second reaper polling interval.

**Result:** All 100 deliveries eventually succeeded after worker termination and recovery.

## Security Notes

### SSRF Protection

`is_safe_url()` enforces HTTP/HTTPS schemes and rejects private, loopback, link-local, reserved, multicast, and unspecified IP addresses.

The check is enforced at:

1. Endpoint creation, returning a fast `400` response for blocked destinations.
2. Delivery time, accounting for potential DNS changes between registration and execution.

Set `ALLOW_LOCAL_URLS=true` only for local development.

**Known limitation:** The SSRF check resolves the hostname, then the worker resolves it again to connect. A DNS-rebinding time-of-check-to-time-of-use (TOCTOU) window remains.

Production hardening would pin the resolved IP for the connection while preserving the original HTTP `Host` header and TLS hostname verification.

### Webhook Signing

Requests are signed using HMAC-SHA256 over:

    {timestamp}.{raw_body}

Receivers should validate the signature and reject requests where:

    abs(current_time - timestamp) > 300 seconds

### API Key Storage

API keys are stored as SHA-256 hashes. Plaintext keys are returned only once during seed generation.

### Network Exposure

Docker Compose binds PostgreSQL, Redis, and the API to `127.0.0.1` by default.

## Project Documentation

Detailed engineering documentation is available under `docs/system-design/`:

- System architecture
- Delivery lifecycle and state transitions
- Entity relationship model
- API specification
- Architectural decision records (ADRs)
- Trade-offs and design defenses

## Development Roadmap

All planned core milestones have been implemented and verified.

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
- [x] Delivery visibility and dead-letter replay API
- [x] Observability (`/metrics` with live Prometheus gauges)
- [x] Dockerfile and full containerized deployment
- [x] Load testing and measured throughput/latency
- [x] Chaos testing and measured crash-recovery time
- [x] SSRF protection and local-development security defaults

---

**RelayForge is complete. Its core design claims are implemented, tested, measured, and documented.**
