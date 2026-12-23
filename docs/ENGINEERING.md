# Engineering guide

The [README diagram](../README.md) shows the runtime. The Next.js server forwards same-origin requests to FastAPI. The API accepts bounded, authenticated input. A worker claims durable PostgreSQL jobs, constructs evidence and finalizes reports. Indexes and cached results are derived. The database holds the cited excerpts. An isolated test container can exercise roles that the running UI never receives.

## Follow one run

| Step | Code and interface | Check |
| --- | --- | --- |
| FR-01–04, collect and retrieve | `POST /api/v1/ingest/logs` and `/api/v1/ingest/docs` in `backend/app/api.py`. Poll `GET /api/v1/jobs/{id}`. | `backend/tests/integration/test_runtime.py` and `m2_checks.py` |
| FR-05–08, investigate | `POST /api/v1/investigations` with an idempotency key and scoped options. Read `GET /api/v1/investigations/{id}` and append `/evidence/{evidence_id}` for a source. See `backend/app/investigations`. | `m3_checks.py`, `m4_checks.py` |
| FR-09, cache | Redis entries are scoped to retrieval inputs and versions. Cache loss must leave canonical evidence intact. | `m4_checks.py` |
| FR-11, recover | Leases and generations fence stale writes. Provider intents bind the input. An ambiguous effect cannot be blindly repeated. | `recovery_checks.py` and `m5_remediation_checks.py` |
| FR-10, experimental evaluation | `eval/` builds synthetic fixtures, inventories claims and scores outputs separately. Evaluation reads use a distinct session capability. Starting an investigation revokes it. | `test_m5_remediation.py`, `test_m5_v3_followup.py` and browser lifecycle tests |
| FR-12, export | Append `/export?format=markdown` or `/export?format=pdf` to the run URL. The server compares scope aliases with pinned values and checks exact public evidence keys before rendering. | `test_export_remediation.py` and `m6_integrity_checks.py` |

The launcher creates a session via `POST /api/v1/session` using the bootstrap header. Subsequent calls use a bearer token in memory. See [the executable example](../scripts/scenario.py) for request bodies. Never share session material.

## Evidence selection and recovery

See the [API contract](API.md) and [reproduction steps](EVALUATION.md). In evidence-tools-v3, both incident log queries use the same pinned ready dataset, incident foreign key, matching source owner, nonempty trace, UTC window and optional release. A trace, service name or impacted-services list cannot confer ownership. An explicitly owned record counts even when its service is absent from the list. Deployments and runbooks remain primary-service context. Ingestion accepts the first valid record for each source ID, skips identical duplicates and rejects conflicts. Check batch-level rejection counts on PARTIAL reports.

PostgreSQL groups by service and severity before folding services beyond ten into a reserved bucket whose space is invalid in service identifiers. At most 55 grouped rows leave the database. The report sums these same rows for each severity and service. The aggregate excerpt preserves the full grouped JSON and digest. Public search pagination does not limit either query. The second query ranks across services within each severity before limiting. The first and last record per level bound the sample at ten. UTC time, release, service and message precede trace and record keys in tie-breaking. The offline adapter quotes the earliest highest-severity row and prefers a contrasting INFO, DEBUG, WARNING, ERROR or CRITICAL row in that order, otherwise the latest remaining row. It displays both chronologically. The excerpt budget is 100 UTF-8 bytes after JSON string escaping, excluding enclosing quotes. Full sanitized messages remain available. Coverage is conditional on the ingested data. Unobserved collection gaps and within-level semantic contradictions cannot be ruled out.

See `backend/tests/r2_checks.py` and `frontend/tests/z-multiservice.spec.ts`. Saved v2 reports keep their original meaning. In-flight runs pinned to incompatible tools fail on resume. Submit a fresh investigation with a new key for the new counts.

Investigations use at most 35 seconds per attempt, three attempts and the original 120-second execution deadline. Queue expiry is separate. Start the same worker again after an interruption. After lease expiry it can recover a private checkpoint, reuse committed tools and provider responses, and recompute an interrupted deterministic offline dispatch with a matching input and zero external attempts. Unknown outcomes stay blocked. Ownership is checked on every publication. Deadline or retry exhaustion ends in FAILED. The legacy operations view estimates lease age assuming 120 seconds and can overstate investigation age. Use the job generation and investigation events for progress.

## Reading evaluation results

The offline strategy selects allowed tools and quotes at most two log excerpts. Retrieval-only and agent runs can retrieve useful material without diagnosing anything. The evaluation protocol pairs inputs and uses repeated execution for stability. Preserve failures and count first repetitions separately. A retrieved relevant document, an exact citation, a correct cause and a human-supported claim are distinct outcomes.

The historical synthetic comparison recorded **0/50 cause-label matches for each strategy**. The deterministic adapter cannot establish diagnostic utility. The templates have limited diversity and relevance labels are provisional. This preview ships no prior evaluation archive. The demo neither reproduces that study nor creates human ratings. Review must account for contradictions and uncited assertions. Two independent human reviews and separate reference adjudication remain pending.

Use this guide and [the changelog](../CHANGELOG.md) for preview scope. Use [the community launcher](DEMO.md) for this checkout.
