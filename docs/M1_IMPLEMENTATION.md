# M1 implementation evidence and blockers

## Current result — 14 November 2026

**M1 READY FOR REVIEW.** The previous runtime blocker is resolved. The acceptance matrix below supersedes the historical partial-implementation notes retained later in this file. No M2 functionality was implemented, no external deployment occurred, and no Docker volume/database was deleted.

### Acceptance ledger

| M1 criterion / source | Status | Actual evidence |
|---|---|---|
| Typed records, UTC/schema/input validation (T2 §3, T7 foundation) | PASS | 41 unit tests; Pydantic HTTP/filter boundary; safe malformed row, excessive integer, invalid Unicode/type/window cases |
| Deterministic fixtures, checkout r17 and five failure families; hidden labels (P3 FR-01, T2 §3) | PASS | Preserved generator tests, 50-case candidate validation, distinct split IDs/templates; actual runtime-image label-file exclusion test; no host data mounts |
| Versioned schema/migrations and seed data (P4 week 1, T7 foundation) | PASS | Two forward/checksummed PostgreSQL migrations, repeated startup without resets; real CLI seed publishes 5 incidents/5 deployments/60 logs |
| Read-only credentials, fixed bounded SQL and allowlist (P3 FR-03/08, T4 tools) | PASS | Real PostgreSQL rejects reader writes/DDL/private session access, API source mutation and worker session access; actual SELECT results, source immutability checks |
| Authenticated ingestion/session boundary (T5 §8, review GATE-D M1) | PASS | Real bootstrap/opaque-session expiry/logout, missing auth, hostile Origin, invalid tool/SQL filter and oversized request cases |
| 202 only after durable redacted acceptance; rejection summary/idempotency (FR-01, T3 API, GATE-A) | PASS | Real HTTP same-key replay and changed-envelope conflict; mixed import persists 60 valid logs and one safe rejection; API killed after 202, DB stopped/restarted, retained payload then consumed |
| Immutable publication, stable evidence and deterministic filters | PASS | READY dataset guarded in DB; exact log/incident/deployment lookup; time boundary, pagination, release/severity filters and cross-type ID collision checks |
| Minimal worker recovery/attempt ownership (GATE-B M1 portion) | PASS | Real subprocess exits after claim and during source transaction; expired lease takeover; stale generation rejected; uncommitted facts roll back; current attempt publishes once |
| Admission/queue bounds and safe dependency failure (GATE-E M1 portion) | PASS | Ten outstanding jobs accepted, next rejected; queued expiry visible; DB-outage health 200/readiness+ingestion 503; worker resumes after DB return |
| Health, reproducible startup, >=20 unit tests, one-command verification (T7 foundation) | PASS | scripts/preflight.ps1, dev.ps1, demo.ps1 and verify.ps1 actually executed; 41 unit tests; total 71 assertions in final real verification run |
| Windows/hardware compatibility and pinned dependencies | PASS | Docker Engine 29.9.3/Compose v5.7.0 Linux backend; container build from requirements.lock; pip check passes; no host pip/GPU needed |
| M2 retrieval/embedding/index checks; M3 reports/model checkpoints/SSE; M4 load/restore | NOT TESTED | Outside M1 scope and not implemented; no inference/benchmark/production-readiness claim |

### Final executed commands and results

- `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/preflight.ps1`: PASS; Docker Compose v5.7.0, Linux daemon.
- `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test.ps1`: **41 passed**, unittest reported 0.281 s. These are a subset of the container suite, not additional unique tests.
- `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/verify.ps1`: exit 0. Final run: **61 passed in 2.86 s** (41 offline + 20 real integration assertions), **6 recovery tests passed in 7.39 s**, then four lifecycle assertions individually passed in **0.48 / 8.41 / 0.49 / 0.44 s**. Total **71**, excluding duplicate earlier runs. Actual HTTP, PostgreSQL, Docker termination/restart and process death; no mocked storage.
- Verification internally uses `docker compose ... run --rm test` (`python -m pytest -q -p no:cacheprovider tests`), then `tests/recovery_checks.py` with worker stopped, then the four targeted `tests/lifecycle_checks.py` assertions around container operations. Tests preserve all volumes and use project `traceops-m1-verify`, port 18000, separately from dev.
- `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev.ps1`: PASS after fixing a readiness race; migration/startup now waits for ready before returning.
- `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/demo.ps1`: PASS; authenticated session, idempotent DB seed, completed SUCCEEDED job with **60 logs / 5 incidents**, session revoked afterward.
- `docker compose --env-file .env -f infrastructure/docker-compose.yml exec -T api pip check`: **No broken requirements found**.
- Idle Docker observation: dev API 56.51 MiB, worker 35.4 MiB, DB 45.29 MiB at observation. This is not a peak-load measurement or RAM guarantee.
- Source PDFs rehashed; both original SHA-256 values match REQUIREMENTS.md.

The first container pytest attempt failed collection because its entry-point invocation omitted the package root. Corrected to `python -m pytest` and reran successfully. The first dev+demo attempt exposed a startup-readiness race; fixed and actual demo rerun passed. A final integrity check added rejection of colliding IDs across log/incident/deployment types, followed by the final full suite above.

### Implementation inventory and decisions

Added API, auth, SQLAlchemy engines, durable admission, leased worker, fixed search/evidence resolver, seed CLI and checksummed migrator under backend/app. Added migrations 001/002, requirements.in plus fully pinned Linux requirements.lock, Dockerfile/.dockerignore, Compose and real integration/recovery/lifecycle tests. Added Windows Docker-resolution/init/dev/demo/verify scripts, updated preflight/offline test command, .env.example, README/API documentation and project memory. Preserved the original domain/parser/generator; parser gained a safe rejection for Python's numeric digit limit.

M1 runs API/worker/PostgreSQL plus the one-shot migrator. Redis/frontend/index/model services are not represented by placeholders; they enter their documented later milestones. The worker publishes bounded immutable ingestion batches without LangGraph; graph checkpoints/investigations are M3. Current migration tables cover M1 facts/control/auth only; document/report/feedback schemas arrive with their owning milestone, rather than unused empty features now.

Concrete reviewed-scope completions: one-hour opaque bearer sessions, UUID idempotency keys, bounded JSON envelope containing JSONL and metadata, UTC half-open windows, offset pagination, exact source resolution, three-attempt 120-second leases. API sync DB handlers execute in FastAPI's threadpool with bounded SQLAlchemy pools, not on the event loop; asynchronous provider/retrieval work and performance validation remain later milestones. No arbitrary SQL, shell or network tool exists.

### Remaining limits (no M1 blocker)

Single-host synthetic-data scope only. Source-pattern redaction is not comprehensive DLP. Session bootstrap is local single-user, not multi-tenant identity. Logical canonical-input retention cap is 64 MiB and admission fails closed; no automatic destructive cleanup. A 120-second lease bounds an ingestion attempt, and failed attempts retry at most three times. Default admission is conservatively ten outstanding total rather than ten waiting plus one active. Health/readiness describe API/DB, not worker liveness. Full telemetry, resource/load tests, backup/restore, semantic claim support, distributed spans and provider billing behavior are not M1 claims.

The Windows tool process had a stale PATH and sandbox-restricted access to the new per-user Docker directory. Approved Docker access and scripts/docker.ps1 resolved this. Host Python still lacks pip; container installs remove that dependency. `.env` was generated locally with random values, excluded from image/version control, never printed; preserve it alongside the named DB volumes. Future migration failures suppress SQL/tracebacks that could include role-password literals.

Next milestone is **M2 Retrieval and Evidence**, after user review. Embedding model and final vector backend remain M2 decisions. No unresolved M1 decision currently requires intervention.

## Historical initial implementation report (superseded by current result)

Scope authorization: the user's lead implementation engineer request authorizes M1, including its architecture-review amendments. Follow-up explicitly approved (1) single-user session bootstrap with an environment-provided bootstrap secret and (2) trace_id-linked logs only for M1. Full distributed-span ingestion is not part of this authorization. M2-M6 remain unimplemented.

## Verified implementation

- `backend/app/schemas/records.py`: frozen typed log/incident/deployment records; explicit factory validation of schema version, exact fields, UUIDs, identifiers, UTC, severity, impacted services, incident interval and commit format. Standard-library domain models are independent of the planned Pydantic HTTP adapter; that adapter is not implemented.
- `backend/app/ingestion/jsonl.py`: bounded UTF-8 JSONL parsing (5 MiB input, 64 KiB line, 10,000 physical rows, 8 KiB message), safe per-row rejection codes, valid-row preservation, duplicate/conflicting source-ID detection, canonical redacted hash and versioned pattern masking. This is parsing only, not a persistence or 202 acceptance API. Duplicate rows are explicitly counted, not silently dropped.
- `backend/app/fixtures.py`: deterministic versioned generation across five source failure families, main r17 deployment regression, successful log controls, separate tuning/held-out message templates, stable opaque source IDs, linked incidents/deployments/logs, content hashes and evaluator labels in separate output trees. Writes refuse existing directories and publish manifest last.
- `scripts/test.ps1`, `seed.ps1`, `preflight.ps1`: Windows commands with failure exit codes. Test/seed wrappers restore prior PYTHONPATH even on failure. No writes outside the workspace are needed for generated artifacts.

## Actual checks

1. `python -m compileall -q backend/app` completed successfully after the first core component.
2. First unit run: 37 tests, one failure revealing card redaction consumed a following space. Fixed the card boundary and reran after adding surrogate-message and fixture-size/regression tests.
3. `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test.ps1`: **40 tests ran, all passed**, 0.342 seconds reported by unittest on the verified run. Covers mixed validity, limits, duplicates/conflicts, unsafe field types, UTC, invalid Unicode, safe rejection details, redaction, deterministic fixtures, label separation, file hashes and output refusal.
4. `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/seed.ps1`: succeeded; generated 5 incidents, 5 deployments, 60 logs and separate labels for tuning seed 17.
5. `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/preflight.ps1`: failed as intended, reporting missing Docker. No database or API acceptance tests ran. The test runner is standard-library unittest; planned pytest/HTTP/database dependencies have not been installed.

## Remaining blockers and limits

Docker, PostgreSQL server/client, and a dependency-install-capable Python environment were not found in the checked commands/standard installation locations. Available Python is MSYS Python 3.12.11 without pip. Docker/virtualization setup is needed before PostgreSQL integration can be exercised locally. M1 is **PARTIAL / runtime-blocked**, not accepted. No SQLite or fake durable backend substitutes for PostgreSQL.

Auth bootstrap and trace scope now have user decisions, but session transport/expiry and DB/API contracts still require implementation review. Migrations, least-privilege grants, SQLAlchemy/FastAPI/Pydantic adapters, database seeding, authenticated 202 ingestion, durable accepted inputs, worker claim/fencing/recovery, health/readiness and SQL search are not implemented. Accordingly GATE-A, non-model GATE-B/D/E, reader-write denial and persistence acceptance remain outstanding. Source 20+ unit-test count is met; the milestone's integration and security obligations are not.

Synthetic pattern masking is not comprehensive PII/secret detection. It is tested for defined emails/card patterns/bearer tokens/key-value secrets and user identifiers; only synthetic inputs are supported. Factory validation must be used at input boundaries; direct dataclass construction is not an external validation interface. Parser hashes identify canonical redacted content, not raw request-byte identity; the future idempotency contract must account for this distinction. Same-ID redacted records are compared after normalization.

Generated scenarios are deliberately small, observational examples. They do not simulate live service failure, guarantee causal ambiguity coverage or demonstrate production realism. Healthy log entries provide local controls, not a separately scored negative-control benchmark. Held-out templates are distinct but not a claim of generalization. File permissions/mount isolation still need container tests; directory separation alone is not an authorization boundary.

Next work remains M1, not M2: establish supported runtime, pin only M1 dependencies, implement migrations/roles and authenticated durable ingestion/worker/search, then run required PostgreSQL crash/privilege/idempotency checks. Never label the whole milestone complete solely because the offline tests pass.
