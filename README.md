# RelayForge

**Reliable webhook delivery infrastructure, built from the ground up.**

RelayForge is an asynchronous webhook delivery platform designed to handle event ingestion, endpoint subscriptions, delivery retries, and failure recovery.

Built with **Python, FastAPI, PostgreSQL, and Redis**, the project explores the engineering challenges behind reliable event-driven systems, including transactional outboxes, worker orchestration, idempotency, delivery guarantees, and observability.

> **Status: In Development**
>
> RelayForge is being designed and implemented incrementally. Follow the repository to track its progress, explore the architecture, and see how the system evolves from design to implementation.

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

| Component             | Technology      |
| --------------------- | --------------- |
| API                   | Python, FastAPI |
| Database              | PostgreSQL      |
| Queue                 | Redis           |
| Background Processing | Python Workers  |
| Monitoring            | Prometheus      |

## Project Documentation

Design documentation is developed alongside the implementation.

- System architecture
- Delivery lifecycle and state transitions
- Entity relationship model
- API specification
- Architectural decision records (ADRs)

## Development Roadmap

- [x] Functional requirements
- [x] Non-functional requirements
- [x] Data entities and schema design
- [x] API specification
- [ ] Architecture and workflow diagrams
- [ ] Database implementation
- [ ] Event ingestion and idempotency
- [ ] Transactional outbox and queue relay
- [ ] Background delivery workers
- [ ] Retry and dead-letter processing
- [ ] Security and observability
- [ ] Testing and deployment

---

**RelayForge is a work in progress.** Follow along as the design evolves into a working webhook delivery platform.
