# JobPulse (English summary)

JobPulse is a multi-module job aggregation and hiring-intelligence project. The main documentation is in Chinese (see [README.md](README.md), [docs/PRD.md](docs/PRD.md), [docs/PLAN.md](docs/PLAN.md)); this page summarizes what exists and how far it goes.

## How it was built
The code was written with AI coding agents under my review, following the plan in `docs/PLAN.md` and tracked through GitHub issues. Generated code is checked with tests and build gates.

## Modules worth reading
- `services/subscription-java` — Java 21 / Spring Boot 3 service: subscriptions and job-change events over Kafka, JPA persistence, JWT auth, a transactional outbox with a relay, Testcontainers integration tests. `./gradlew build` passes (needs Docker for the integration tests).
  - Known limits: the EMAIL channel only logs (no SMTP), and matching scans all active subscriptions for every event.
- `services/ml-py` and `eval/RANKING.md` — a contrastive fine-tune of a small embedding model (e5-small, PyTorch) on about 3,000 title-to-description pairs, with offline ranking evaluation across several random seeds, MLflow tracking and ONNX export.
  - Result: a clear gain on in-distribution queries, no statistically significant gain on demand-style queries. The evaluation report states this plainly.
- `services/nextjs`, `deploy/` — web front end and deployment material (Docker Compose; Helm and k3s notes).

## Status
A personal portfolio project. Not deployed to production, no real users.
