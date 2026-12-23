# Local preview API

Use the UI origin, normally `http://127.0.0.1:18361/api/v1`. [Executable client](../scripts/scenario.py) shows headers, bodies, polling, citation checks and sign-out. All data is synthetic. Apply the current contract here ahead of historical M1 instructions.

## Access and limits

GET /health returns alive with historical milestone M1. GET /ready tests database access and returns ready with schema_version 1. Neither confirms worker progress. Check the accepted status URL and tool trace. POST /session with X-Bootstrap-Secret yields an access_token. Keep it in memory as an Authorization Bearer token. Sessions last one hour. DELETE /session revokes the token. Default X-Session-Purpose is investigation. Use evaluation for completed evaluation reads only. Active investigations block evaluation access and starting a run revokes prior evaluation grants.

Use application/json and a UUID Idempotency-Key on job submissions. Accepted jobs return 202 with a status_url. Reuse a key for identical retries only. A changed input can return 409 idempotency_conflict. Defaults include 30 bootstrap and 120 authenticated requests per minute, 16 active HTTP requests, a five-second body read and a 6 MiB request cap. Admission allows 10 queued or running jobs, 64 MiB cumulative canonical payloads and a default 512 MiB database budget. Errors carry an error code. Expect 401/403 for access, 404 for missing records, 409 for state or integrity conflicts, 413 for oversized payloads, 422 for invalid input, 429 for capacity or rate limits and 503/504 for unavailability or deadlines.

## Data and retrieval

| Method and path | Contract |
|---|---|
| POST /ingest/logs | Supply incidents (1–100), deployments (0–100) and jsonl (5 MiB, 10,000 lines, 64 KiB per line). Each v1 log needs UUID id and incident_id, service, UTC ts, severity, message (up to 8,192 UTF-8 bytes), trace_id, release and schema_version 1. Unknown owners and missing identifiers are rejected. |
| GET /jobs/{id}, /datasets, /incidents | Job state, generation and sanitized summary. Batch accepted, rejected and duplicate line numbers are separate. Datasets lists up to 50 ready datasets with incidents. Incidents requires dataset_id and accepts service, status, start/end, release, severity, limit and offset. |
| POST /search/logs, /search/aggregate, /search/deployments | dataset_id and UTC [start,end) up to seven days, optional service and release. Logs and aggregate also accept severity and incident_id. Without an owner these are dataset searches. Log and deployment pages default to 100 with limit 1–500 and offset 0–10,000. Aggregates cover the whole eligible set. Deployment context has no incident owner. |
| POST /ingest/docs, /search/docs | Jobs for 1–20 versioned documents or a query (1–2,000 characters) with UTC as_of. Optional corpus_id, service, release, kind, top_k (1–20), candidates (20–256). Metadata filtering after candidate selection can reduce recall. |
| GET /evidence/{key} | Dataset UUID and record UUID joined by a colon, or doc followed by a colon and chunk UUID. General lookup does not establish investigation membership. |

Use [record definitions](../backend/app/schemas/records.py) and [retrieval schemas](../backend/app/retrieval/schemas.py) for exact fields. Redaction policy patterns-v2 scrubs supported synthetic patterns and legacy read projections. Preserve identifiers exactly. Never rely on pattern matching to sanitize real data.

## Investigations and evaluation

POST /investigations takes incident_id, question (1–2,000 characters), options with dataset_id and optional corpus_id, start, end, release, provider (offline here) and strategy (agent or retrieval_only). The default scope begins ten minutes before incident start and ends one minute after incident end. The window includes its lower bound and excludes its upper bound. Only deployment and runbook context uses the primary service filter. Incident logs span all services, subject to the optional release filter.

GET /investigations/{id} returns the pinned snapshot, phase, traces and terminal report. Append /events for SSE progress with Last-Event-ID, or /evidence/{key} for exact run membership. Log ownership requires a matching incident in the pinned dataset. Trace IDs correlate records within that scope. Documents and deployments are shared context. The summary gives incident severity totals and quote count. New agent reports with a verified aggregate include `service_counts`, an array of observed services with `total` and nonzero severity counts. An empty array means no matching logs. An absent field gives no service breakdown. After the first ten service names in database order, `Other services` combines the remainder. Each observation from a log names its source service. The aggregate evidence contains service, severity and count rows. Historical v2 reports retain their primary-service scope. Unknowns state sample counts, window, exclusions and limits. A truncated quotation is a literal prefix. Inspect the full linked source. DONE indicates workflow completion with quotes, INCONCLUSIVE lacks qualifying observations, PARTIAL indicates incomplete input or execution, FAILED records failure. None determines diagnosis.

Append /export?format=markdown or /export?format=pdf for terminal reports, or /export-authorization to recheck access. Exports enforce report identity, exact references, quotation and digest checks, 64 sources, 1 MiB input and 4 MiB output. POST /feedback takes investigation_id, rating and optional notes after completion. GET /operations returns local counters. GET /evaluations lists completed publications and GET /evaluations/{id} returns the comparison JSON. See [evaluation guide](EVALUATION.md).
