# TraceOps M1 independent adversarial acceptance audit

Date: 14 November 2026. Decision: **REJECT M1 acceptance pending remediation.**

## 1. Executive verdict

The reported 61 unit/integration, 6 process-recovery and 4 container-lifecycle checks were independently rerun against a newly created PostgreSQL volume and all passed. The Windows wrapper's 41 overlapping unit tests also passed. Those results are real, but the unconditional M1 readiness conclusion is not supported.

Additional probes reproduced two High findings: the documented logical storage cap is bypassable, and supported card-number patterns can pass through validated non-message fields into stored evidence. Other confirmed defects concern effective writer privileges, malformed-input classification and the session-count race. Bounded ingress/deadline claims also exceed their demonstrated enforcement.

Normal admission and publication transaction boundaries held in the scenarios tested. No false 202 before commit, permanent-table write through the reader role, SQL injection, unauthorized HTTP data access, or conflicting double publication was demonstrated. This is a rejection of acceptance based on specific defects, not a claim that every reliability mechanism is broken.

No application source, migration, existing configuration, project plan or original implementation test was changed. Only this report and reproducible audit probes were added under `docs/audits/`. No M2 work, deployment, GitHub operation or volume/database deletion occurred.

Severity: High means supported input violates an essential security/resource contract. Medium means a confirmed correctness/least-privilege gap or a materially overstated reliability boundary. Low means hardening/observability/contract precision. No Critical finding is established. SQL-credential-dependent findings are explicitly distinguished from HTTP-reachable defects.

## 2. Scope, authority and evidence boundaries

Reviewed AGENTS.md, PLANS.md, TASKS.md, REQUIREMENTS.md, M1_IMPLEMENTATION.md, API_M1.md, relevant PDR/TDR text from the previously extracted root PDFs, and all current M1 Python modules, migrations, tests, dependency files, Docker configuration and PowerShell entry points. PDR p3 FR-01/03/08, p4 reliability/security and data-foundation exit criteria; TDR p2 ingestion/trust boundaries, p3 schema/API, p4 fixed SQL/concurrency, p5 authentication/idempotency and p7 foundation acceptance are the primary source anchors. M2/M3 requirements are not retroactively imposed on M1.

Audited file hashes are in [probes/source-hashes.json](probes/source-hashes.json), covering 35 implementation/configuration/script files. The source PDFs still match REQUIREMENTS.md's SHA-256 values. This audit does not claim power-loss, host-disk-loss, production-load, vulnerability-scan, or universal prompt-injection assurance.

Environment observed: Docker Engine **29.9.3**, Linux containers/WSL2, Compose **v5.7.0**. Audit project `traceops-m1-audit-20261114`; new volume `traceops-m1-audit-20261114_postgres`; API bound to **127.0.0.1:18080**. Original dev/verification projects and their volumes were left intact. Audit upgrade testing additionally created database `audit_upgrade_e37614bad63d4203aea82fcc24f18762` inside this new cluster. It was retained, not dropped.

Tests use the actual SQLAlchemy/psycopg/PostgreSQL path and HTTP service. Fault injections use real process exits, connection termination, SQLAlchemy execution-event delays/failures, and one audit-only PostgreSQL delay trigger. These are controlled timing/failure injections, not mocked persistence. Direct-role attacks require possession of that role's credentials; no remote credential-compromise path was established.

## 3. Acceptance criteria traceability

PASS means the scoped scenario passed, not a proof for all possible failures. FAIL denotes a reproduced contract violation. INSUFFICIENT EVIDENCE denotes an unproven bound or excluded failure class.

| Requirement / reported guarantee | Source / implementation | Audit result | Evidence |
|---|---|---|---|
| Seeded incidents/deployments/logs, typed schema and deterministic fixtures | PDR FR-01; TDR p2/p7; records.py/fixtures.py | PASS for tested fixtures | 41 unit cases, real imports/seed, independent forward-upgrade retains 60 logs |
| Invalid records reported, valid rows preserved | PDR FR-01; parser/prepare/API | FAIL for PostgreSQL-invalid character | A04; U+0000 returns 503 before acceptance rather than an actionable validation result |
| HTTP 202 follows atomic durable acceptance | Review GATE-A; service.py accept | PASS in tested rollback/interruption/restart scenarios | Dataset/job transaction rollback, terminated admission backend, API kill after 202, DB restart; durability settings on |
| Idempotent concurrent starts and conflict handling | TDR p5; service.py/API hash | PASS same input/key concurrency; contract ambiguity on equivalent metadata | Eight requests -> one job; changed input 409; A10 key-order false conflict |
| One leased owner; stale attempts cannot corrupt publication | Review GATE-B; worker.py | PASS for honest-worker races and crash points | Two publishers -> one commit; two claimers -> one owner; expiry rolls back; old generation rejected |
| Published datasets and accepted inputs immutable under effective runtime grants | Plan immutable snapshots, least privilege; migrations | FAIL as a DB-enforced boundary | A03; worker can reopen/append, API can rewrite acknowledged input/generation |
| 120-second lease bounds processing | Review bounded-work gate; M1 report | INSUFFICIENT as a hard execution deadline | A07; only start/end ownership checks and per-statement timeouts, no overall cancellation |
| Reader role prevents permanent writes/private access | PDR FR-08; migrations/search.py | PASS for permanent tables; narrower than "SELECT only" | Independent denials have SQLSTATE 42501; A08 temporary writes succeed |
| Search allowlist, parameterization, deterministic ordering and exact source lookup | PDR FR-03/08; search.py/API | PASS tested cases | Existing filter/injection/pagination/time/citation cases rerun; semantic support of future reports is not tested |
| Sessions authenticate, expire and revoke | TDR p5; auth.py | PASS normal expiry/logout/malformed-token cases | Existing cases rerun, four independent malformed-header cases return 401 |
| Maximum 100 sessions | API_M1.md; auth.py count/insert | FAIL under widened genuine concurrency | A05; 99 + two requests -> 101 |
| Redact supported sensitive patterns before persistence/evidence output | PDR p4/TDR p5; parser/prepare | FAIL across non-message fields | A02; synthetic card sentinel stored and returned |
| Ten outstanding jobs, queue expiry and safe outage responses | Review GATE-E; admission/worker/API | PASS tested cases | Twelve concurrent requests -> ten 202/two 429; expiry visible; true DB outage returns 503 |
| 64 MiB cumulative canonical-input budget | API_M1.md; service.py:29 | FAIL | A01; 74,831,323 canonical bytes charged as 3,722,664; further HTTP upload accepted |
| Bounded ingress and complete safe error observability | PDR reliability/security; API middleware | FAIL/INSUFFICIENT | A06 retained partial bodies; A09 early denials lack common headers/log path |
| Windows/container setup, pinned Python packages and migrations | PDR reproducibility; TDR p7 | PASS within observed environment; limited reproducibility claim | Fresh audit build/start, wrapper execution, 001->002 upgrade, altered-history refusal; mutable base tags remain |
| All five worker-death boundaries | User audit mandate | PASS scoped process/transaction cases | Before processing: queued accepted input; during/before publication: exits roll back; during terminal publication: RUNNING/PENDING remain visible; after commit: SUCCEEDED not reclaimable |

## 4. Independently executed commands and results

All commands ran from the repository root. Docker CLI was resolved via scripts/docker.ps1; actual executable:

```powershell
$docker = 'C:/Users/wibblebonk/AppData/Local/Programs/DockerDesktop/resources/bin/docker.exe'
$env:API_PORT = '18080'
$c = @('compose','--env-file','.env',
       '-f','infrastructure/docker-compose.yml',
       '-f','docs/audits/probes/compose.audit.yml',
       '-p','traceops-m1-audit-20261114')
```

| Exact executed command / entry point | Actual result |
|---|---|
| `powershell -NoProfile -ExecutionPolicy Bypass -File docs/audits/probes/baseline.ps1` | Fresh isolated build/start; 61 passed in 3.55 s; 6 recovery passed in 8.47 s; four lifecycle assertions passed individually in 0.68/12.65/0.78/0.67 s; script exit 0 |
| `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test.ps1` | 41 passed in 0.901 s; these overlap the 61 |
| `powershell -NoProfile -ExecutionPolicy Bypass -File docs/audits/probes/adversarial.ps1` | 13 probe outcomes established in 12.06 s; exit 0. Several tests deliberately assert reproduced defects, not acceptance |
| `& $docker @c run --rm --no-deps test python -m pytest -s -q -p no:cacheprovider /audit/test_edges.py` | 4 passed, 1 failed in 14.36 s. Initial session-race expectation was not reproduced: [200,429]. Expired-session cleanup serialized requests; not counted as a product defect from that run |
| Same command targeting `/audit/test_edges.py::test_defect_session_cap_is_not_atomic_under_concurrent_inserts` after correcting the audit precondition | 1 passed in 50.96 s: two 200 responses, 101 active sessions. Existing audit-only insert-delay trigger also delayed prefill. No production fix was made |
| Same command targeting `/audit/test_http_observation.py` | 2 passed in 5.82 s: missing early-denial headers; 24 unauthenticated partial bodies remain open after five seconds, health still 200 |
| Same command targeting `/audit/test_external_storage.py` | 1 passed in 1.62 s: already retained JSON text 75,020,711 bytes, another authenticated request returns 202 and publishes |
| Same command targeting `/audit/test_contract_edges.py` | Key-order probe passed; malformed-token harness initially failed client-side because HTTPX refuses trailing-space `Bearer ` header. No server conclusion drawn from that failure |
| Same command targeting `/audit/test_contract_edges.py::test_malformed_credentials_rejected` after using wire-valid malformed headers | 1 passed in 0.39 s: empty/Basic/bare Bearer/unknown Bearer all return 401 |
| `& $docker exec traceops-m1-audit-20261114-db-1 psql -U postgres -d traceops -Atc 'SHOW synchronous_commit; SHOW fsync; SHOW full_page_writes;'` | `on`, `on`, `on`; does not simulate host power loss |
| Sanitized audit-only log inspection and Docker inspect | API log lacked tested card/header markers; DB error log contained NUL payload marker `valid-prefix`. Mount is audit volume; host binding is loopback:18080. Raw logs/credentials were not printed |

There are 71 passing original test cases and 23 additional distinct audit probes with established final outcomes; that is **not** 94 acceptance passes. Several probes confirm contract failures. Two exploratory harness failures and the precondition corrections are recorded above rather than suppressed.

Reproducibility: run baseline then adversarial, edges, HTTP observation, external-storage and contract probes in order against a **fresh** audit project. Probe state is intentionally persistent; do not blindly replay on the same volume. Baseline now refuses an existing volume and supports `-Project <new-name> -Port <unused-port>`; adversarial supports the same parameters. For later commands substitute that project/port in `$c`. The audit-only session-delay trigger remains in the retained cluster. Select a new project to replay; never reset an old database to make a test pass.

## 5. Findings and required remediation

### A01 — High — Logical storage accounting is compression-dependent and bypassable

**Confirmed, normal supported admission path; also reachable over authenticated HTTP.** `backend/app/ingestion/service.py:29` sums `pg_column_size(payload)` for existing rows, then adds uncompressed canonical bytes for the new row. These are incompatible units. PostgreSQL documents that column size reflects compression. [PostgreSQL size functions](https://www.postgresql.org/docs/17/functions-admin.html#FUNCTIONS-ADMIN-DBSIZE).

**Reproduce:** `/audit/test_adversarial.py::test_defect_storage_cap_counts_compressed_values` accepts/publishes eighteen valid ~4 MiB batches of 500 short-identity logs with repeated 8,000-character messages. They fit input limits. Read-only canonical measurement then counted **74,831,323 bytes**, while admission charged **3,722,664**, against **67,108,864**. `/audit/test_external_storage.py` confirmed a further real HTTP request returned 202 after the limit was exceeded.

**Impact:** the claimed logical retention ceiling is not enforced; highly compressible inputs can consume substantially more logical data, processing and response volume than budgeted. Neither total physical DB size nor eventual host exhaustion was proven bounded by this check.

**Required:** persist immutable canonical byte counts at admission and update/reserve one consistently defined budget in the admission transaction. Separately measure physical disk/WAL growth if that is a resource goal. Regression tests must include compressible/incompressible inputs and concurrent near-limit submissions, asserting rejection before 202 with no orphan dataset/job.

### A02 — High — Known sensitive-pattern redaction misses validated non-message fields

**Confirmed via HTTP, DB read and evidence endpoint.** `backend/app/ingestion/jsonl.py:79` redacts only message. `backend/app/ingestion/service.py:42` checks service/release only on incident/deployment metadata, not log trace_id/service/release or impacted_services. `records.py:19` permits digit-only identifiers.

**Reproduce:** the metadata-redaction probe sets a synthetic supported card-pattern sentinel `4111111111111111` as log trace_id and an impacted_services entry. HTTP returns 202; canonical payload retains it; successful publication's evidence endpoint returns it unchanged.

**Impact:** the required supported-card masking/rejection boundary can be bypassed without malformed input. This is not merely failure to detect an unknown secret pattern. Actual customer data was not used; local synthetic-only operation limits current exposure.

**Required:** apply one field-aware policy across every persisted/output string, including nested metadata. Reject or pseudonymize identifier fields while preserving intended joins; do not silently break stable IDs. Test DB inputs, evidence responses, rejection paths and server/application logs for each defined pattern. A synthetic-only disclaimer does not establish redaction correctness.

### A03 — Medium — Runtime grants permit acknowledged-input rewrites and READY reopening

**Confirmed SQL-role capability, not an unauthenticated HTTP exploit.** `001_foundation.sql:42` grants API UPDATE on all columns of jobs/datasets although current API admission needs insertion/reading. `:44` grants worker INSERT and unrestricted control-table UPDATE. `002_publication_guard.sql:3` only tests the mutable dataset status; no transition guard prevents READY -> PENDING.

**Reproduce:** direct `traceops_api` UPDATE changed an acknowledged job's payload, request_hash and generation. Direct `traceops_worker` transaction changed READY to PENDING, appended a deployment and restored READY; the reader observed deployments increase from one to two under the same dataset ID. No superuser was needed for these operations.

**Impact:** accepted input is not immutable against runtime write privileges, and the DB publication guard does not establish an immutable version boundary. A buggy or compromised runtime with these credentials can alter provenance or bypass publication fencing. Honest current API routes do not expose arbitrary SQL, and normal-worker concurrency tests did not corrupt data.

**Required:** revoke unused table/column privileges; protect immutable job input/hash/key/dataset references and irreversible dataset transitions in the database. Constrain claim/finalization mutations to the intended state/attempt invariants. Add tests using each real runtime role, including reopen/append and payload rewrite attempts; keep the existing honest-worker race tests.

### A04 — Medium — PostgreSQL-invalid content is misreported as an outage

**Confirmed via HTTP.** `records.py:78` accepts a UTF-8 message containing U+0000; canonical JSON escapes it, but PostgreSQL JSONB rejects it in `accept()`'s jobs INSERT. `api.py:53` maps every SQLAlchemyError to `database_unavailable` 503.

**Reproduce:** set one otherwise valid log message to `valid-prefix\u0000invalid-postgres-character`, submit normally. Response is **503 database_unavailable**, while `/ready` returns **200**. No premature 202 occurred. The transaction rolled back; a mixed batch's valid rows were not imported or accompanied by a row-level NUL rejection.

**Impact:** clients retry a permanently invalid request as if the DB were transiently down; invalid-row reporting and diagnostics are inaccurate. Audit DB error logs also included the rejected payload marker. SQLAlchemy's client-side hide_parameters does not configure PostgreSQL server logging.

**Required:** validate PostgreSQL-representable text before admission, report invalid log rows safely, and distinguish expected input/integrity failures from connectivity/availability errors using specific exceptions/SQLSTATE. Configure DB error logging to avoid uncontrolled bind-value disclosure. Test a mixed NUL/valid batch and assert actual persisted counts and truthful 4xx/row-summary semantics.

### A05 — Medium — Session cap has a count-then-insert race

**Confirmed under genuine concurrency with an audit-only timing delay.** `backend/app/auth.py:30` counts sessions, then independently inserts at `:32`; there is no serialization or reservation protecting the limit.

**Reproduce:** ensure expired-session cleanup has already run; arrange 99 live audit sessions. A test-only BEFORE INSERT trigger sleeps 0.5 seconds to widen the transaction overlap. Two concurrent valid bootstrap calls both return **200**, leaving **101** live sessions. Initial probe with expired rows did not reproduce this because the cleanup DELETE accidentally serialized the contenders; that confounder was removed and recorded.

**Impact:** the documented maximum is not an invariant. This does not mint sessions without a bootstrap secret, but resource caps cannot rely on favorable timing.

**Required:** serialize session creation/limit checking or use an atomic capacity reservation in PostgreSQL. Include concurrent tests with zero expired rows as well as cleanup contention, validating cap and response behavior. Do not treat the delay trigger as a production fix.

### A06 — Medium — Upload-byte limits do not bound unauthenticated ingress lifetime/concurrency

**Confirmed missing controls and limited observation; resource exhaustion remains a hypothesis.** `backend/app/api.py:43` buffers the body before authentication/rate limiting and awaits request.stream without an application body deadline. `backend/Dockerfile:11` sets neither a Uvicorn concurrency cap nor an equivalent admission bound.

**Reproduce:** the HTTP observation probe opened **24 unauthenticated incomplete POST bodies** and retained all after five seconds; a separate health request still returned 200. All sockets were then closed. No outage/OOM, maximum connection count or indefinite-duration experiment was attempted.

**Impact:** one request's 6 MiB limit does not establish a total memory/connection/work bound. Slow or concurrent local clients can retain work before auth controls apply. Loopback binding limits the network threat surface but is not a resource bound.

**Required:** define/enforce request-body deadlines and maximum concurrent ingress/work, reject appropriately before buffering large bodies where feasible, and test slow/chunked unauthenticated bodies with bounded test resources. Preserve truthful 413/429/503 behavior. A production-scale DoS claim is not made here.

### A07 — Medium — Lease expiry fences commit but does not stop processing at the deadline

**Confirmed structural limitation, with small controlled expiry experiment; default 120-second overrun not load-tested.** `worker.py:36` checks the lease once before looping over source inserts; `:65` checks it again at terminal UPDATE. `db.py:19` limits individual statements, not the entire transaction. There is no renewal or whole-attempt timer.

**Evidence:** with the supported two-second test lease, a real execution-event delay of 2.3 seconds during an insert lets processing continue past expiry; publication subsequently raises and all facts roll back. Competing claimers still serialize correctly. A slow sequence of otherwise sub-five-second statements can accumulate far beyond 120 seconds before the final check.

**Impact:** correct stale-commit rejection is weaker than the report's statement that a 120-second lease bounds an attempt. Expired work can hold locks and occupy the sole worker, delaying recovery. Conflicting committed outputs were not demonstrated.

**Required:** define whether the bound is a publication lease or a hard execution deadline. Enforce a whole-attempt deadline/cancellation with safe rollback if the documented execution budget remains 120 seconds; check progress during batches rather than only after all inserts. Test delayed sequences and competing workers without weakening fencing. No new queue architecture is required.

### A08 — Low — The reader is not literally SELECT-only at the database level

**Confirmed role capability; permanent fact writes remained denied.** Database TEMPORARY is inherited through PUBLIC, and migrations do not revoke it. As `traceops_reader`, CREATE TEMP TABLE and INSERT into that table succeeded. Independent permanent-table/DDL/private-session attempts were denied with **SQLSTATE 42501**, not merely a generic DB error.

**Impact:** the strongest wording about read-only credentials exceeds effective privileges. No API write tool or persistent-data mutation through this role was found. Temporary writes can consume resources if the credential is used outside the fixed query path.

**Required:** revoke unneeded TEMPORARY where compatible and test effective privileges, or explicitly narrow the approved credential claim. PostgreSQL documents PUBLIC's default CONNECT/TEMPORARY grants. [PostgreSQL privileges](https://www.postgresql.org/docs/17/ddl-priv.html).

### A09 — Low — Early security/size denials skip common observability and headers

**Confirmed via HTTP and control flow.** `api.py:42` and `:49` return before the X-Correlation-ID/no-store/nosniff assignment and structured request log at `:55`.

**Reproduce:** hostile Origin returns 403 and an oversized body returns 413; both lack correlation and nosniff headers. Code proves these branches bypass the normal request-log call. This does not demonstrate secret leakage.

**Required:** route early responses through a common response/log finalizer, preserving safe error bodies and avoiding raw request logging. Add assertions for security-denial telemetry and headers, not just status codes.

### A10 — Low — Equivalent nested metadata can cause an idempotency conflict

**Observed behavior confirmed; intended canonicalization contract needs clarification.** `api.py:122` hashes model_dump_json(), retaining nested dictionary key order. `service.py` uses that digest in place of its sorted canonical JSON digest. The parser's canonical_hash is not the API idempotency identity.

**Reproduce:** submit an envelope, then the identical Python dictionary content with only the first incident object's key order reversed, using the same key. Results: **202, 409**, despite equal validated data. Top-level model field ordering and nested ordering therefore have different semantics.

**Impact:** clients reconstructing equivalent JSON can receive false conflicts. This is not duplicate admission or data corruption; a deliberately byte-oriented policy could allow it, but the docs should state that precise policy rather than imply canonical semantic identity.

**Required:** define/version retry identity. Canonicalize metadata consistently if semantic equality is intended; preserve whatever explicit raw-JSONL identity policy is chosen. Test whitespace/key ordering, UUID normalization, omitted defaults, equivalent timestamps and schema/redaction-version changes.

## 6. Test-quality assessment

Existing tests do use real infrastructure; excessive mocking is not the main weakness. The problems are narrow assertions, favorable schedules and shared state:

- Permission tests (`tests/integration/test_runtime.py:137`) accept **any** DBAPIError: timeout, missing table or malformed SQL can masquerade as permission enforcement. The audit required SQLSTATE 42501 and separately found TEMPORARY write capability.
- Citation tests at `:120` check ID equality, not exact excerpt bytes/hash/version. Pagination at `:186` checks disjointness, which empty pages also satisfy. These need positive cardinality and exact-content assertions.
- `test_raw_sensitive_text_never_persists` covers message only and searches job/fact text, not every field, evidence output or DB logs. It missed A02/A04.
- Original suites contain no concurrent admission/claim/publish tests. Queue-cap tests are sequential. Audit concurrency established useful positives and uncovered A05.
- Recovery timing sleeps 2.2 seconds around a two-second lease; tests assume exclusive ownership of an otherwise empty queue and a stopped background worker. Loaded hosts, simultaneous runs or residual jobs can change which job is claimed. There are no per-test namespaces/cleanup guarantees.
- Original migration test only counts two files/checksums in an already-initialized schema. This audit independently exercised 001 -> populated data -> 002, preserved 60 logs and confirmed applied-file tampering is rejected. Credential mismatch, failed-role bootstrap and concurrent upgrade failure paths remain untested.
- Tests/lifecycle scripts have a fixed verification project/port and persistent volume. Repeated runs retain jobs, sessions and rate counters; overlapping runs can interfere or exhaust caps. `verify.ps1` restores API_PORT on failure but does not guarantee service restoration if it fails after stopping DB/worker.
- The outage assertion attempts ingestion with a deliberately invalid session against a stopped DB. It exercises auth's dependency failure, not a commit acknowledgement lost mid-write. Audit backend termination adds a stronger admission failure case; exact COMMIT-ack loss/power failure remain untested.
- File-name searches for `ground_truth.json` are weaker than proving all evaluator-derived information is inaccessible. The runtime image contains tests and generator code. No model/file-read tool exists in M1, so a current label-exfiltration exploit is not claimed; reassess before model tooling.
- Base image tags and an installation freeze give version selection, not content-addressed builds or evidence of security patch currency. No dependency vulnerability scan was executed. Pinned compatibility is not equivalent to verified security.
- `migrate.py` reads normalized text while its test hashes raw bytes. CRLF conversions can produce inconsistent checksum expectations; this is a static portability risk, not a demonstrated failure in this checkout.

The original counts are accurately reproducible, but the gate should require each intended invariant and negative path, not a number of passing tests.

## 7. Reliability/security conclusions and evidence gaps

Admission's `with engine('api').begin()` exits before a new 202 return; dataset/input/job commit together. PostgreSQL settings synchronous_commit/fsync/full_page_writes were on. Controlled pre-job failure left no orphan dataset; terminating a blocked admission backend produced 503 and no job. API/DB restart after acknowledged acceptance retained input. Commit-ack ambiguity still requires idempotent retry, and no host-power-loss guarantee is inferred.

Publication uses a locked job row plus generation/live-state checks and a transaction covering facts, terminal state and dataset READY. Tested duplicate publishers, expiry takeover and death around terminal updates did not partially publish or double commit. Renewal is absent by design; safe rollback after an expired attempt is proven more strongly than bounded execution time. Durable integrity against overprivileged writers is a separate failure from ordinary-worker concurrency.

Single-user global idempotency/session scope is consistent with the approved local user model; missing tenant scoping is not a current vulnerability. Bootstrap secrets are environment-provided, bearer sessions are random with stored digests, expiry/logout work, and no cookie-based session is used. Tested malformed credentials return 401. No auth bypass was found.

Audit application logs did not contain the tested card sentinel or bootstrap-header name; this limited negative scan is not proof that no secret can be logged. PostgreSQL's error log contained the malformed payload marker. Full logs and real secret values were not exposed in the report.

Remaining hypotheses/unexecuted work: actual memory exhaustion from ingress, host/disk loss, malicious dependency behavior, comprehensive secret detection, default-lease worst-case latency, and complete provider/model safety. None is upgraded to a confirmed exploit. M2/report semantic correctness is outside this audit.

## 8. Remediation gate

Before M1 acceptance, require:

1. A01: atomic, consistent logical-byte budget with real HTTP/concurrency tests near the boundary.
2. A02/A04: field-complete defined-pattern policy and PostgreSQL-safe row validation; truthful error taxonomy; safe DB/application logging evidence.
3. A03: immutable accepted inputs/irreversible publication transitions enforced against actual runtime-role mutations; least necessary grants.
4. A05: atomic session-cap enforcement under competing bootstrap transactions.
5. A06/A07: explicit, enforced ingress/attempt bounds or an explicitly reviewed narrowing of the acceptance claims, with tests showing actual timeout/cancellation behavior.
6. A08-A10: resolve or formally accept the precise low-severity privilege/observability/idempotency limitations; add regression tests for the chosen contracts.
7. Rerun existing suites and new invariant tests on a fresh isolated database, including a data-preserving migration upgrade from the audited schema. A passing test that asserts the known defect is reproduction evidence, not remediation evidence.

These are bounded changes within the approved API/PostgreSQL/worker architecture. No new broker, database engine, service fleet or M2 feature is proposed. This audit has not implemented any remediation.

## 9. Final acceptance decision

**REJECT.** There is enough evidence to reject the blanket M1 acceptance claim, rather than merely return INSUFFICIENT EVIDENCE: supported requests violate the specified redaction/storage controls and session-limit concurrency invariant. Core transactional behavior has substantial positive evidence and should be preserved during remediation.

Keep the prior implementation report as historical claims. This audit does not silently rewrite TASKS.md/PLANS.md or fix application behavior. Resume acceptance only after targeted fixes and independent regression verification. Audit resources are retained for inspection; do not point normal dev commands at the mutated audit database.

Final preservation check: all 35 implementation/script/configuration hashes still match the audited snapshot; both PDF hashes match the source register. Audit API/worker/DB containers were stopped after evidence collection. Docker listing confirmed the original six dev/verification containers remained running and all three named PostgreSQL volumes remained present. No volume or database was removed.
