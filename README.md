
# RelayForge

**Reliable webhook delivery infrastructure, built from the ground up.**

RelayForge is an asynchronous webhook delivery platform designed to handle event ingestion, endpoint subscriptions, delivery retries, and failure recovery.

Built with **Python, FastAPI, PostgreSQL, and Redis**, the project explores the engineering challenges behind reliable event-driven systems, including transactional outboxes, worker orchestration, idempotency, delivery guarantees, and observability.

> **Status: In Development**
>
> RelayForge is being designed and implemented incrementally. The core schema and idempotent event ingestion path are live. Delivery workers and retry/recovery machinery are in progress.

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

# 3. Copy environment template and adjust if needed
cp .env.example .env

# 4. Run database migrations
alembic upgrade head

# 5. Seed a test producer application
python -m scripts.seed

# 6. Start the API
uvicorn app.main:app --reload
```

The API is now available at `http://localhost:8000`, with Swagger documentation at `http://localhost:8000/docs`.

### Verify Ingestion Works

```bash
curl -X POST http://localhost:8000/api/v1/events \
  -H "Authorization: Bearer rf_live_testkey123" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: test-key-001" \
  -d '{"type":"payment.succeeded","payload":{"amount":4999}}'
```

Returns `202 Accepted` on the first call, and `200 OK` with `Idempotent-Replay: true` on duplicate requests.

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
- [ ] Endpoint and subscription management
- [ ] Transactional outbox and queue relay
- [ ] Background delivery workers
- [ ] Retry and dead-letter processing
- [ ] Security signing (HMAC-SHA256) and observability
- [ ] Testing and deployment

---

**RelayForge is a work in progress.** Follow along as the design evolves into a working webhook delivery platform.
