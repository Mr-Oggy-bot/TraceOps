# TraceOps ordered task ledger

Current status, 14 November 2026: **M1 implemented and verified; awaiting user review.** Session bootstrap via environment secret and trace_id-linked logs were explicitly approved. Verified implementation/acceptance matrix: [docs/M1_IMPLEMENTATION.md](docs/M1_IMPLEMENTATION.md). M2 has not started. The current status overlay supersedes historical planning rows below.

| Task | Verified current status |
|---|---|
| M0-APPROVAL | DONE for M1; no approval for deployment/later implementation |
| M1-01 | DONE: domain/HTTP/DB contracts in docs/API_M1.md; session/trace scope resolved |
| M1-02 | DONE: actual Docker/Compose verified; fully pinned container Python dependencies; pip check passes |
| M1-03 | DONE: API/worker/PostgreSQL Compose, health/readiness and Windows entry points verified |
| M1-04 | DONE: two checksummed migrations, private roles, real permission and source-immutability tests |
| M1-05 | DONE for M1: deterministic five-family fixtures/controls, isolated labels and runtime image checks; scored benchmark remains M5 |
| M1-06 | DONE: real authenticated durable input/job API, rejection summaries, idempotency, worker takeover/fencing verified |
| M1-07 | DONE: fixed read-only log/deployment/aggregation and incident search, versioned exact source lookup |
| M1-GATE | PASS: 61 unit/integration + 6 recovery + 4 container lifecycle assertions; no outstanding M1 blocker |

Adversarial review completed: [docs/ARCHITECTURE_REVIEW.md](docs/ARCHITECTURE_REVIEW.md), AR-01 through AR-22. Its GATE-A through GATE-I and the amendments below define acceptance; M1 portions are now verified in the current ledger above. Later mitigation work remains planned. The original ordered planning ledger below is retained as history, not current completion status.

| Order / ID | Status | Task / dependencies | Acceptance criteria |
|---|---|---|---|
| 00 / A1 | DONE | Inventory and read sources | PDR 5/5 and TDR 7/7 pages extracted/read/rendered/visually inspected; checksums and formatting limitations recorded |
| 01 / A2 | DONE | Requirement and risk extraction, after A1 | All 12 FRs, seven NFRs, product/technical/evaluation obligations and interfaces mapped to source pages, components and milestone checks; gaps separated from recommendations |
| 02 / A3 | DONE | Engineering design and memory, after A2 | AGENTS.md, PLANS.md, TASKS.md and docs/REQUIREMENTS.md exist; hardware plan, dependencies, acceptance gates, MVP and production path documented |
| 03 / M0-APPROVAL | AWAITING USER | Approve implementation scope | User explicitly approves M1 or another concrete scope; unresolved choices recorded without silently rewriting source requirements |
| 04 / M1-01 | PLANNED | Freeze foundation contracts, after approval | Input schemas/UTC/window/service rules, job statuses, limits, idempotency behavior, API errors, auth bootstrap and source/schema extensions reviewed; trace_id-only proposal explicitly resolved |
| 05 / M1-02 | PLANNED | Verify development prerequisites and select compatible pinned dependencies, after approval | Windows/Compose/virtualization/resources inventoried; lock tooling and versions documented; only authorized installations made; no GPU requirement for initial path |
| 06 / M1-03 | PLANNED | Scaffold backend/infrastructure/scripts, after M1-01/02 | Modular skeleton, health/readiness, PowerShell commands, minimal Compose persistence and secret-safe example configuration; clean boot documented |
| 07 / M1-04 | PLANNED | Database migrations and privilege boundaries, after M1-01/03 | Source tables plus approved required provenance/jobs fields; independent reader/control/migration permissions; reader mutation and disallowed access denied by PostgreSQL |
| 08 / M1-05 | PLANNED | Deterministic generator and label isolation, after M1-01 | Main r17 regression and negative controls reproducible by seed; five-family generator specification; versioned manifests; evaluator labels inaccessible to runtime and absent from causal IDs |
| 09 / M1-06 | PLANNED | Ingestion and job-status lifecycle, after M1-04/05 | POST logs 202 after durable acceptance; valid rows persist, invalid rows/counts explicit; timestamps/schema/size/redaction tested; same key/body replay safe, changed body conflicts; seed deployments/incidents via documented command |
| 10 / M1-07 | PLANNED | Fixed SQL/log/deployment tools and stable evidence, after M1-04/06 | Typed bounded filters for service/time/release/severity; parameterized queries; stable references and aggregate provenance; no free SQL/model credentials; tool schema examples |
| 11 / M1-GATE | PLANNED | Verify foundation | 20+ meaningful unit tests plus persistence/reader-privilege integration tests; health/ingest/search examples; deterministic seed and one-command tests; valid/invalid/filter/duplicate cases pass; no model needed |
| 12 / M2-01 | PLANNED | Select one embedding/index stack, after M1-GATE | Chroma proposal or documented FAISS replacement; one embedding model/dimension/license/config fixed; compatible Linux-container install; batch memory measured |
| 13 / M2-02 | PLANNED | Document ingestion and versioned chunks, after M2-01 | Runbooks and incident notes ingest; headings, 400-800 approximate token sizes/60-100 overlap configurable; exact versioned text offsets/checksums/ingestion timestamps round-trip |
| 14 / M2-03 | PLANNED | Hybrid retrieval and atomic index publication, after M2-02 | Vector+lexical+RRF; configurable k; source metadata/time filtering; staged index activation, mismatch rejection and persistent reload tested; historical citations remain available |
| 15 / M2-04 | PLANNED | Citation resolver and retrieval fixtures, after M2-03 | Every evidence ID opens exact stored record/excerpt with timestamps/version; labeled query/relevance set and Recall@5 with declared denominator, secondary ranking metric; missing index returns setup error |
| 16 / M2-GATE | PLANNED | Verify retrieval | Tests cover offsets, chunk boundaries, filter selectivity, persistence and reindex provenance; measured retrieval results recorded without invented quality claims |
| 17 / M3-01 | PLANNED | Provider adapter/config and budget, after M2-GATE | User budget/data policy resolved; model/prompt versioned; deterministic fake provider; configured hosted adapter; token/call/deadline limits and usage accounting; no implicit spend commitment |
| 18 / M3-02 | PLANNED | Stateful bounded LangGraph workflow, after M3-01 | NEW through VERIFY and terminal states; SQL/log/deployment/runbook tools; bounded concurrency, dedup/ranking; typed tool traces/summary/status; trusted write persistence outside tools |
| 19 / M3-03 | PLANNED | Grounded report and verification, after M3-02 | Primary/alternate claims, cited evidence, qualitative confidence, timeline, unknowns/verification steps; per-claim evidence mapping; existence separate from support; contradiction/inconclusive/partial cases; no dead citations |
| 20 / M3-04 | PLANNED | Investigation APIs/SSE and protected session, after M3-02 | 202 accepted run, polling/report/status/event stream; auth/ownership checks; version snapshot/timing persisted; protected evidence IDs; critical endpoint examples/tests |
| 21 / M3-05 | PLANNED | UI vertical slice and feedback, after M3-03/04 | Incident library with hidden labels and service/time fields; prompt/progress/tool log; report/evidence drawer; four-value feedback saved; keyboard and contrast checks |
| 22 / M3-GATE | PLANNED | End-to-end slice | Main seeded incident -> running -> report -> citation; insufficient/conflicting evidence cases; trace/model/corpus/tool versions inspectable; labels absent from runtime payloads/indexes; initial usage/cost fields |
| 23 / M4-01 | PLANNED | Durable worker/lease/checkpoint recovery, after M3-GATE | Persisted jobs/events/checkpoints survive restart; one active attempt; interrupted run resumes; no duplicate local records/external mutations; provider crash/billing uncertainty documented |
| 24 / M4-02 | PLANNED | Cache and invalidation, after M2/M3 | Dataset/corpus/index/model/scope-aware keys; TTLs documented; content hash normalization safe; reingestion invalidation tested; Redis loss does not lose runs; no cross-user sensitive answers |
| 25 / M4-03 | PLANNED | Failure, timeout, rate and budget behavior, after M4-01 | Provider timeout/jittered bounded retries, index missing, SQL/whole DB outage, contradictions, unsupported citations and cost exhaustion tested; truthful partial/failed states; no unbounded tasks; explicit run deadlines |
| 26 / M4-04 | PLANNED | Security boundary hardening, after M3-GATE | Injection/writes/shell/egress/oversize/leaks blocked in defined test suite; protected routes/session ownership, secrets redaction and rate limits; data sent to providers restricted; all safety cases pass |
| 27 / M4-05 | PLANNED | Telemetry, SSE recovery and resource/load test, after M4-01/02/03 | OTel spans and redacted JSON correlation logs; reconnect replay behavior; warm/cold concurrent API/run p50/p95, tokens/calls/cache/cost/peak RAM documented; defaults fit measured 16 GB host envelope |
| 28 / M4-GATE | PLANNED | Reliability gate | Retry/idempotency/resume/cache/failure/auth tests pass; complete persisted trace; safety suite 100% pass; no false durability claim during DB outage |
| 29 / M5-01 | PLANNED | Freeze benchmark/rubrics, planned from M1 and finalized before tuning | At least 50 reproducible cases across five families; separate tuning/held-out manifests and evaluator-only labels; cause rubric/relevance judgments/claim audit defined; generator leakage review; proposed 50 held-out decision recorded |
| 30 / M5-02 | PLANNED | Paired retrieval-only baseline and agent, after M4-GATE/M5-01 | Identical input/corpus/config manifest, declared model/budget parity; per-case output, pass/fail and error categories; replay excluded from live score/latency; repeat variability documented |
| 31 / M5-03 | PLANNED | Quality audit and performance report, after M5-02 | Actual top-1/Recall@5/support/coverage with denominators/exclusions; aspirational targets distinguished from outcomes; human claim audit; actual p50/p95/tokens/cost; all citation links and safety cases pass; failures published |
| 32 / M5-04 | PLANNED | Evaluation UI and exports, after M5-02 | Baseline/agent comparison, per-case failures/wrong-answer gallery, downloadable JSON summary plus CLI JSON/Markdown reports matching stored results |
| 33 / M5-05 | PLANNED | Reproducible release/demo, after M5-03/04 | Clean Windows/Compose boot -> seed -> test -> investigate -> evidence -> evaluate; named-volume index reuse; public README/architecture/API/security docs; 3-minute demo video; implemented/planned distinction; no unmeasured claims |
| 34 / M5-GATE | PLANNED | MVP acceptance review | Source deliverables and M1-M5 gates evidenced; target shortfalls explicitly reviewed; safety/citation failures block release; no production-readiness claim |
| 35 / M6-01 | DEFERRED P2 | Report export, after separate scope approval/M5 | Completed report Markdown/PDF with correct content, resolvable citations, readable PDF layout and no label/secret leakage |
| 36 / M6-02 | DEFERRED | Production readiness, after separately approved scope | Real-data threat model, identity/authorization, retention, TLS/secrets/egress, dependency review, backup/restore and DB/index consistency, migration/deployment rollback, capacity/cost budgets and alerts verified in staging |
| 37 / M6-03 | DEFERRED | Optional GPU/cloud/integration expansion | Local model/reranker only after measured memory/quality benefit; GCP only after local gates; full spans/vendors/multi-tenancy require explicit requirements and acceptance criteria |

Final M1 verification: 71 assertions passed across unit/integration/recovery/container lifecycle suites; separate Windows wrapper ran 41 unit tests (overlapping subset). Dev startup, DB seed demo and dependency checks passed. No benchmark metrics exist. Stop for user review before M2; do not interpret this as production readiness.

## Review amendments to existing task IDs

| Existing tasks | Status | Additional acceptance / ordering |
|---|---|---|
| M1-01/03/04/06, M1-GATE | PLANNED | Freeze admission/state ownership and redacted durable-input contract; bootstrap auth before usable ingestion. Create minimal worker claim/attempt-generation machinery now; GATE-A and non-model GATE-B/D/E pass. 202 input survives API crash, changed-body idempotency conflicts, stale attempt cannot publish |
| M1-05, M5-01 | PLANNED | Immutable READY dataset batches and explicit incomplete-import metadata; freeze template-disjoint tuning/held-out split before tuning; future notes unavailable to earlier incidents |
| M2-02/03/04, M2-GATE | PLANNED | GATE-C crash/corruption/pinning checks; bounded filter candidates; exact citation text retained independently of derived indexes; enforce input format limits |
| M3-01/02/03/04, M3-GATE | PLANNED | Graph attempt namespaces and terminal finalization reconciliation; paid-call intent/reservation/unknown-outcome policy; GATE-B/D/E including budgets, unauthorized SSE and wrong-claim/right-citation cases |
| M3-05 | PLANNED | Safe evidence/report/feedback rendering; malicious HTML, script URLs and remote-image payloads cannot execute or fetch; auth/CSRF and keyboard checks |
| M4-01/03/05, M4-GATE | PLANNED | Basic durability already exists from M1/M3; extend it with GATE-F/G/H load/fault/restore/incompatible-resume cases. Record queue age, lease age, pool wait, storage and reserved cost; cap SSE/telemetry buffers |
| M4-02 | PLANNED | Redis disabled/corrupt/evicted cannot lose work or bypass budgets; bounded misses and key isolation; no cached authorization/spend authority |
| M5-02/03, M5-GATE | PLANNED | GATE-I rubric/denominators, uncited claims and abstentions; retain safety/citation-integrity release blockers and explicit review of aspirational target shortfalls |

M4-01 no longer means durable worker design begins in M4; it verifies and hardens the foundation. M6 production restore work extends the local M4 drill rather than being the first recovery test. No additional always-on service is authorized by these amendments.
