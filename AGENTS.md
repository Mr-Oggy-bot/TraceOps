# TraceOps engineering rules

## Authority and current stage

- Source of truth: root `TraceOps_AI_PDR.pdf` (5 pages) and `TraceOps_AI_TDR.pdf` (7 pages), v1.0, 11 November 2026. Preserve these files unchanged.
- Read `docs/REQUIREMENTS.md`, `PLANS.md`, and `TASKS.md` before work. Requirements carry page/section references; proposed decisions are not approved requirements.
- Current stage: M1 implementation and real PostgreSQL/API/worker verification completed on 14 November 2026; awaiting user review. See `docs/M1_IMPLEMENTATION.md`. Do not begin M2 or deploy externally without subsequent authorization.
- Update requirement mappings, interface decisions, tasks and evaluation cases together when scope changes. A P0 change requires explicit reconciliation with both source documents.

## Product and trust boundaries

- Build an evidence-grounded payment/checkout investigation assistant. No autonomous remediation, arbitrary SQL, shell tools, production credentials, or production writes.
- Treat queries, logs, runbooks and retrieved content as untrusted data. Enforce tool allowlists, typed arguments, scope limits and read-only SQL in server code.
- Separate ingestion/control-plane writes from agent evidence reads. Never give model-facing tools the ingestion or migration role.
- Use synthetic data initially. Redact sensitive values before persistence, model calls, logs and telemetry. Never commit secrets or `.env` files.
- Keep evaluator labels out of runtime images, mounts, retrieval indexes, tool responses and prompts. Scenario IDs must not encode causes.

## Conventions and quality

- Follow the planned modular backend and TypeScript UI structure in `PLANS.md`; avoid extra services without a measured need.
- Use typed schemas, UTC timestamps, stable source/evidence IDs, explicit schema/dataset/corpus/model/prompt/tool versions, and versioned migrations.
- Preserve exact citation provenance and historical excerpts. Valid IDs alone do not prove a claim is supported; expose uncertainty and contradictions.
- Bound work, retries, query windows, payload sizes, concurrency, tokens and costs. Persist progress and verified partial evidence; never fabricate success.
- Test critical endpoints, query restrictions, citation resolution, redaction, cache invalidation, idempotency and failure recovery. Publish measured results with configurations and exclusions.
- Keep dependency versions pinned once selected. Verify compatibility before installation; no assumed hardware throughput or fixed latency SLA.
- Support Windows development with PowerShell entry points and Linux containers; keep indexes in named volumes. Budget for 16 GB RAM and 8 GB VRAM; hosted inference is the proposed default.
- Describe implemented versus planned behavior honestly. Do not publish benchmark, coverage, safety, or resume claims before verification.
