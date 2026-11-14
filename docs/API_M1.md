# M1 contracts and operations

Frozen for the approved local, synthetic-data, single-user scope on 14 November 2026. Source references: PDR pp3-4 FR-01/03/08 and reliability/security constraints; TDR pp2-3 ingestion/API, p4 fixed tools, p5 authentication/idempotency, p7 foundation gate. Additional lifecycle/search routes complete the reviewed M1 design; they do not implement M2/M3.

## HTTP inventory and examples

Base: `http://127.0.0.1:8000`. Every protected route requires `Authorization: Bearer <opaque-session-token>`. The bootstrap credential is loaded from environment, not a request body or URL. Tokens expire after one hour; only SHA-256 token digests persist. All sessions represent the same local user. No cookies are used; cross-origin requests are rejected, so cookie-CSRF semantics do not apply. Published DB ports are absent. Port 8000 binds to IPv4 loopback only.

| Route | Example request / expected behavior |
|---|---|
| GET /api/v1/health | No auth, 200 `{status:alive,milestone:M1}`; does not imply DB readiness |
| GET /api/v1/ready | No auth, 200 only when application and reader DB tables are queryable; 503 on DB failure; does not claim worker liveness |
| POST /api/v1/session | `X-Bootstrap-Secret` header from `.env`; 200 access_token/token_type/expires_in, 401 invalid, 429 rate/session cap |
| DELETE /api/v1/session | Bearer auth, 204 revokes current token; reused token returns 401 |
| POST /api/v1/ingest/logs | Bearer auth and UUID `Idempotency-Key`; JSON envelope below; 202 job_id/status_url/replayed only after canonical input commits |
| GET /api/v1/jobs/{UUID} | Bearer auth, 200 id/dataset_id/state/generation/summary/timestamps, 404 unknown, 422 invalid UUID |
| GET /api/v1/incidents?dataset_id={UUID}&limit=2&offset=0 | Bearer auth; READY datasets only; optional service/status/start/end/release/severity filters; ordered by timestamp,ID; items/next_offset |
| POST /api/v1/search/logs | Bearer auth, filter object below; stable dataset-scoped evidence IDs, deterministic timestamp/ID order |
| POST /api/v1/search/deployments | Same scope/time/service/release filters; returns stable deployment evidence IDs. Severity applies to logs/aggregation only |
| POST /api/v1/search/aggregate | Fixed severity counts, dataset/filter snapshot and query_version; persistent aggregate report citations belong to M3 |
| GET /api/v1/evidence/{dataset_uuid}:{source_uuid} | Bearer auth; exact stored redacted log/incident/deployment plus schema/dataset version; 404 unresolved, 422 malformed |

Request example for ingestion (use generated fixture values, not the illustrative strings here):

```json
{
  "jsonl": "{one complete version-1 log record}\n{another log record}\n",
  "incidents": [{"id":"UUID","scenario_id":"UUID","service":"checkout","impacted_services":["checkout","payment"],"started_at":"2026-01-18T00:00:00Z","ended_at":"2026-01-18T00:20:00Z","status":"resolved","schema_version":1}],
  "deployments": [{"id":"UUID","service":"checkout","release":"r17","deployed_at":"2026-01-17T23:58:00Z","commit_sha":"40 lowercase hexadecimal characters","schema_version":1}]
}
```

This is JSONL **inside a bounded JSON envelope**, allowing seeded incident/deployment metadata to be atomically scoped to the same dataset without introducing extra public mutation routes. Optional scenario_id must match every incident's scenario_id. `scripts/demo.ps1` is the executable end-to-end example; the tests contain full valid payloads for each protected endpoint. `app.seed` is a trusted control-plane CLI using the API role; it does not give mutation access to read-only tools and never reads evaluator label files.

Example search body using a dataset_id from the completed job:

```json
{"dataset_id":"UUID","start":"2026-01-17T00:00:00Z","end":"2026-01-19T00:00:00Z","service":"checkout","severity":"ERROR","limit":100,"offset":0}
```

Filters use UTC, half-open `[start,end)` windows, maximum seven days; limits 1-500 and offset <=10,000. Unknown fields, invalid severity/UUID/identifiers and unsupported tools are rejected. SQL is selected from fixed code templates with bound values. The reader role has SELECT on facts/dataset metadata only, no sessions/jobs, writes or schema creation. The worker has source INSERT/control UPDATE, no source UPDATE/DELETE or session access. The API has control/session access, no source writes. Only the one-shot migration service receives the admin credential.

## Admission, states and recovery

- Raw HTTP envelope <=6 MiB; JSONL bytes <=5 MiB, each physical line <=64 KiB, <=10,000 rows; message <=8 KiB. Oversized envelope returns 413; bounded invalid JSONL rows are reported individually. Valid metadata is required for the dataset. No raw rejected values persist.
- Conservative M1 cap: **10 outstanding jobs total**, rather than ten waiting plus one active. This is within the reviewed resource ceiling. Admission serialized in PostgreSQL; same UUID idempotency key and same validated request envelope replay the same job, changed envelope returns 409. SHA-256 original-envelope digest persists, not original unredacted bytes.
- Stored canonical inputs include redacted logs, metadata, explicit rejection codes/line numbers and duplicate counts. Dataset UUID identifies an immutable published batch; source UUID is stable within it. Cross-type source-ID collisions are rejected before acceptance so citation resolution cannot be ambiguous. READY publication and terminal summary are one transaction. Unknown incident references become explicit rejections.
- Queue age >30 minutes becomes visible EXPIRED; one active ingestion job globally. Default lease 120 seconds, at most three attempts. Expired attempts are reclaimed with incremented generation. Stale/expired publication returns false or rolls back; failed attempts never commit partially inserted facts. No heartbeat extension is needed for these capped ingestion jobs; completion must fit within the lease. There are no paid calls.
- States: QUEUED -> RUNNING -> SUCCEEDED/PARTIAL; exhausted attempts -> FAILED; unclaimed old jobs -> EXPIRED. Summary carries accepted/rejected/rejection details/duplicate lines. Dataset is PENDING until READY, or FAILED for an expired/exhausted job.
- Canonical job inputs have a 64 MiB cumulative storage admission budget. M1 retains jobs and canonical facts; no automatic deletion. Once full, reject new admission with 429 until an explicitly reviewed retention operation is approved. This cap is logical input storage, not a claim that PostgreSQL physical storage is 64 MiB. M4 adds backup/restore and broader capacity verification.
- Bootstrap limited to 30 attempts/minute, authenticated operations to 120/minute, maximum 100 unexpired sessions. Rate counters live in PostgreSQL, not process memory. A DB outage refuses acceptance with 503; liveness stays 200. Structured logs include correlation IDs/status/duration, never request bodies, auth headers or DB error SQL.

Missing/invalid input returns safe `{error:code}` responses; correlation IDs accompany normal handled responses. Bearer secrets/session values never belong in query strings, source records, tools or logs. Pattern redaction is limited and synthetic-only; this is not general secret detection or production authorization.

## Dependency and migration reproducibility

Docker uses Python 3.12.8-slim and PostgreSQL 17.2 tags; direct and transitive Python dependencies are pinned in requirements.lock from the verified Linux image. Base-image tags are not immutable digest locks and no comprehensive vulnerability audit is claimed. `pip check` verifies the installed Python dependency set. Future upgrades require rerunning M1 checks.

Checksummed migrations use a PostgreSQL advisory transaction lock and reject modifications to an already-applied SQL file. Both migrations are forward-only. Startup never drops/reset tables or databases; roles are created only when absent. To rotate existing credentials, use an explicit reviewed database operation rather than editing .env and expecting migration to replace passwords. Preserve .env and named volumes together. No application/admin credential is compiled into an image.

Implementation references consulted: [SQLAlchemy engine configuration](https://docs.sqlalchemy.org/en/20/core/engines.html) and [FastAPI security](https://fastapi.tiangolo.com/tutorial/security/). The deployed session implementation and compatibility are demonstrated by local tests rather than inferred from those references.
