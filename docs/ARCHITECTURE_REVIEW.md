# Adversarial architecture review

11 November 2026. Design review only; no application exists to penetration-test or load-test. Findings are failure scenarios inferred from the proposed design, not observed vulnerabilities. Source requirements remain authoritative; mitigations and numerical test profiles below are recommendations awaiting implementation approval.

Reviewed: PDR v1.0 pp1-5, TDR v1.0 pp1-7 using the previously verified extraction and requirements inventory; AGENTS.md, PLANS.md and TASKS.md. `P`/`T` identify PDF page and section. Plan section references refer to the design reviewed before this amendment. Source hashes remain in REQUIREMENTS.md.

## Verdict and severity

Suitable direction for a single-user synthetic-data MVP after closing the high-severity design gaps. Not an available production service. A single-host failure is acceptable for this scope if acknowledged and recoverable; silent evidence corruption, unbounded spend and false success are not.

Critical = a demonstrated or unavoidable catastrophic failure in the intended scope; none established without implementation. High = plausible data loss, unauthorized disclosure, unsupported investigation results, uncontrolled cost, or broken core behavior. Medium = bounded availability, performance, delivery or measurement risk. Severity describes consequence, not proof of exploitability. High findings must have tested mitigations before their affected milestone, not necessarily before any coding begins.

## Findings

### AR-01 — High: one host and database are a shared failure domain

**Evidence:** T3 schema puts logs, facts, runs and evidence in PostgreSQL; plan Architecture adds jobs/checkpoints/events there. T6 section 12 suggests continuing with independent log evidence on SQL failure. Compose and all volumes share one Windows host.

**Impact:** DB loss removes log retrieval, authorization/session data, durable acceptance and report persistence together. Disk loss can remove both DB and index. Replicas on this same laptop would not solve host loss.

**Mitigation:** Accept local downtime explicitly. Reject new acceptance with 503 when durable storage is unavailable; never promise a persisted partial report then. Process restart recovery and a backup/restore drill belong in MVP. Separate process-crash recovery (committed DB records retained) from disk disaster recovery (restore only to last verified backup). Publish measured restore time and backup age. No production availability claim or invented RPO/RTO. Owner STORE/OPS; M1 and M4.

### AR-02 — High: 202 can acknowledge work whose input is already lost

**Evidence:** T3 ingestion APIs return a job ID; plan Data flow step 2 requires a durable job but does not specify durable upload bytes. M4 carries most crash-recovery work.

**Impact:** API restarts after acknowledging a request can leave a valid job pointing at a vanished temporary file. A job row alone does not satisfy reliable acceptance.

**Mitigation:** For small bounded MVP uploads, validate/redact and persist canonical input plus rejection summary/hash with the job and idempotency record in one PostgreSQL transaction before 202. Never retain raw secrets in rejection text. Reject files exceeding the configured limit before acceptance. Later external blob storage would require a separate publish/reconciliation protocol. Kill API immediately after 202 and prove processing succeeds from durable input. Owner API/DATA; M1.

### AR-03 — High: job, graph and report state can disagree

**Evidence:** Plan AD-05 and Data flow step 8 save jobs, checkpoints, reports, events and quality flags without defining transaction ownership; T4 specifies terminal states.

**Impact:** A report may be committed but checkpoint replay regenerates it; DONE may appear without a report; a crash can leave runs permanently RUNNING.

**Mitigation:** Jobs own admission/attempt scheduling; LangGraph checkpoints own execution position; investigations/report records own client-visible terminal outcomes. Events are projections, never another workflow authority. Atomically finalize report, evidence associations, terminal state and completion event with a unique finalization key. Library checkpoint commits may be separate: reconcile on restart, detect already-finalized output, and never regenerate it merely because a checkpoint lags. Reference large evidence by ID in checkpoints. Test crashes on each side of every boundary. Owner RUN/STORE; M1 contract, M3 verification.

### AR-04 — High: lease expiry is not proof the old worker stopped

**Evidence:** Plan API and lifecycle restarts an attempt after lease expiry. No stale-writer rejection is specified.

**Impact:** A paused worker can wake after replacement, overwrite newer output, publish a stale corpus or spend on a second inference call.

**Mitigation:** One configured worker initially; atomic claim plus monotonically increasing attempt generation. Gate heartbeat, application writes and finalization on current unexpired generation. Isolate checkpoint namespace per attempt; recover from the recorded prior checkpoint, never allow stale checkpoint writes to become authoritative. Stage index writes per generation and publish only via a guarded DB pointer. Stop dispatching when lease ownership cannot be confirmed. This prevents stale commits, not an already-started provider call. Test a deliberately paused old worker resumed after takeover. Owner RUN/STORE; M1 foundation, M3 graph integration.

### AR-05 — High: retry-safe runs do not imply exactly-once provider charges

**Evidence:** P3 FR-11 promises no duplicate external effects; T5 idempotency; plan acknowledges ambiguous provider outcomes but gives no dispatch policy.

**Impact:** Timeout/crash after provider execution can lead to repeated billing; nested SDK and workflow retries multiply calls.

**Mitigation:** Persist request intent and a conservative cost reservation before each call; record provider request IDs/results, unify retry ownership and use provider idempotency only when actually supported. Mark unknown outcomes explicitly and keep their reservation charged against the local budget. Default to no automatic redispatch of an ambiguous paid call; an explicit retry uses a new reserved attempt. Distinguish exactly-once local finalization from external billing uncertainty. Inject response-loss failures. Owner RUN/OBS; M3. LangGraph persistence is not an external transaction coordinator; see implementation references below.

### AR-06 — High: index publication has no cross-store atomicity

**Evidence:** T2 corpus_version and plan Data flow step 4 describe atomic activation across PostgreSQL plus vector/lexical files without a crash protocol.

**Impact:** DB may point at missing/partial files or lexical and vector results may use different versions. An old report can silently resolve to new text.

**Mitigation:** Immutable generation directory containing vector index, lexical snapshot and manifest; validate completeness/hashes before marking it ready. Change the active generation pointer only in PostgreSQL after durable files exist. Run captures one generation and source snapshot; startup verifies referenced files and refuses mismatches. Rebuild missing derived files from canonical text with pinned configuration. Retain pinned generations until runs finish; old citations resolve canonical DB excerpts even after search-index cleanup. Test crashes before and after pointer update. Owner RAG/STORE; M2.

### AR-07 — High: version labels do not create a consistent evidence snapshot

**Evidence:** Plan freezes dataset_version but does not forbid mutations under that version; T4 gathers tools concurrently; FR-01 allows partial ingestion.

**Impact:** Aggregates, deployment timeline and logs can come from different dataset states. Late-arriving records can change the apparent cause; rejected rows can bias the report.

**Mitigation:** Publish immutable READY dataset batches with source-ID uniqueness scoped to dataset/version, content-conflict detection and explicit accepted/rejected counts. Tools require the same dataset version. Expose ingestion completeness and timestamp coverage as evidence limitations. Specify UTC half-open intervals and tie ordering by stable ID. Pin incident-note availability so future postmortems do not leak into an earlier investigation. Test ingestion during investigation and duplicate conflicting rows. Owner DATA/TOOLS; M1-M2.

### AR-08 — High: SQL roles do not sandbox a shared process

**Evidence:** Plan AD-06 separates reader and writer credentials, but API/worker share an image and the worker persists state as well as invokes tools.

**Impact:** Module-level restrictions protect model-selected tool calls, not arbitrary code execution in that process. A compromised parser/dependency could use writer credentials. SELECT-only queries can still exhaust resources if broad.

**Mitigation:** No dynamic code, SQL, imports or tool registration from model output. Pass only reader handles to tool modules; worker writer can update control tables, not source facts; never run with migrator credentials. Scope grants/views/functions and set statement, lock and connection limits. Fixed query templates must also constrain rows/time ranges. Describe this as capability discipline within a trusted process, not OS isolation. Defer third-party executable tools; stronger isolation is required before supporting them. Owner TOOLS/STORE; M1/M3.

### AR-09 — High: local authentication is incomplete and scheduled too late

**Evidence:** T5 requires auth; plan AD-08 leaves issuance/bootstrap open; M3 adds protected sessions after M1 ingestion exists.

**Impact:** Exposed ingestion can poison evidence or consume resources. ID-based evidence/evaluation endpoints and SSE can leak records. Browser requests to a local service still need origin/session policy.

**Mitigation:** Establish single-user session bootstrap before accepting non-test input; bind published ports to loopback, keep DB/Redis private, enforce origin/Host checks and CSRF protection for cookie-authenticated mutations. Check authorization on every resource and SSE reconnect; expire sessions and never put tokens in event URLs. UI uses one origin. Do not silently enable multi-user access. Test unauthenticated/cross-origin/foreign-ID requests in M1/M3. Owner API/UI.

### AR-10 — High: model output and evidence can become browser execution

**Evidence:** P4 evidence drawer and report views; T5 treats log/runbook text as untrusted, but no output-rendering policy appears in the plan.

**Impact:** Stored HTML, malicious Markdown links/images or script URLs can execute or exfiltrate content even if agent tools are safe.

**Mitigation:** Render source excerpts as escaped text. Use sanitized Markdown with raw HTML disabled, deny script URLs and automatically loaded remote images, and resolve citations through internal evidence IDs. Add a restrictive content security policy. Test malicious content across source, report, tool trace and feedback display; exported reports need the same policy when later added. Owner UI; M3, before usable UI.

### AR-11 — High: redaction does not cover every storage and egress path

**Evidence:** T5 security/telemetry; plan stores raw-input checksums, queries, tool parameters, excerpts, checkpoints, cached embeddings and errors. No complete data inventory or deletion policy exists.

**Impact:** Secrets can enter provider requests, stack traces, checkpoints, rejection reports or caches. Masking patterns can miss novel secrets or destroy join keys needed for correlation.

**Mitigation:** MVP accepts synthetic data only, including user questions. Apply one versioned redaction policy before durable acceptance and at outbound/telemetry boundaries; preserve correlation using scoped pseudonyms where necessary. Store canonical redacted text, not raw secret-bearing originals. Trace IDs/lengths/hashes and error codes, not unrestricted payloads. Test sentinel secrets through all persistence and provider paths. Define retention for every copy before authorized real data. Provider allowlisting limits destinations but does not make sending sensitive text to that destination safe. Owner DATA/API/OBS; M1-M3.

### AR-12 — High: valid citations can still support false conclusions

**Evidence:** P4 claim traceability, P5 support target; T4 VERIFY; plan adds claim mapping but leaves support method open.

**Impact:** The system may cite an authentic log while inventing causality or following poisoned runbook advice. A second model can repeat the same error.

**Mitigation:** Separate provenance validity, factual support and causal hypothesis. Render unproven causes as hypotheses, preserve contradictory facts, require supporting evidence per substantive claim and expose unknowns. Deterministically reject foreign/missing/version-mismatched IDs; use conservative semantic checks and a human-audited benchmark rather than claiming a semantic guarantee. Test correct citation with wrong claim, misleading but genuine evidence, contradiction and malicious verification advice. Owner RUN/EVAL; M3/M5.

### AR-13 — High: bounded concurrency can hide an unbounded queue and spend

**Evidence:** Plan proposes one active run/two tool calls, T4 per-run budgets; no admission cap, queue age or aggregate monetary limit.

**Impact:** Unlimited 202 jobs exhaust disk and cause huge waits; individually compliant runs exceed total budget. Retries, embedding and verification calls can escape generation-only estimates.

**Mitigation:** Cap queued jobs, input bytes, per-job evidence/tokens, total stored bytes and session/global spend. Reject excess requests before acceptance; distinguish 429 capacity limit from 503 dependency outage. Reserve worst-case configured tokens before provider dispatch, include embeddings/retries/verification, and fail closed if price/budget configuration is unknown. Persist reservations across restarts. Do not rely on an invoice-exact estimate; provider-side limits are additional protection when available. Owner API/RUN/OBS; M1 admission, M3 spend.

### AR-14 — Medium: CPU ingestion, SQL and memory contention are underestimated

**Evidence:** T4 async I/O and worker pools; plan shares 2-3 GB between API/worker/index/embedding and allows tool concurrency. No fixture volume or query plan exists.

**Impact:** CPU embedding can starve heartbeats; broad log scans exhaust DB pools; frontend builds plus indexing can exhaust 16 GB RAM. Small incident count does not bound log volume.

**Mitigation:** Serialize heavy ingestion and investigation initially; move CPU work off the worker's heartbeat/event loop with one bounded executor. Load embedding/index only in worker. Limit DB pools and acquire/release connections per bounded query, never during provider waits. Benchmark query plans for service/time/release filters before adding indexes. Cap upload/row/chunk counts and profile peak host memory during staging, when two generations may coexist. Owner RAG/STORE/OPS; M1-M4.

### AR-15 — Medium: post-fusion filtering can destroy recall

**Evidence:** T4 section 6 explicitly filters after RRF; plan suggests oversampling without a bound.

**Impact:** Global top candidates may all be ineligible. Fetching progressively more can become an unbounded scan; an empty result may be mistaken for absent evidence.

**Mitigation:** Use a finite candidate ceiling, document filtered-result exhaustion, and measure sparse/selective-filter cases. Never return unauthorized candidates to the caller/model; scope eligibility must be enforced before exposure. Keep source-prescribed ordering initially; if it fails recall goals, propose eligibility filtering before retrieval as a documented TDR change. Owner RAG/EVAL; M2.

### AR-16 — Medium: a cache outage can amplify failure

**Evidence:** Redis is called disposable in AD-09, but outage behavior, stampede control and key canonicalization are undefined.

**Impact:** Redis timeout can stall all requests; fallback misses can fan out costly embedding calls; normalization can merge distinct queries or stale authorization scopes.

**Mitigation:** Short cache timeouts, bounded miss path, one active computation per identical key, and identical budgets with cache disabled. Cache failures must not change answer provenance. Key by exact canonical validated request, scope and versions; document normalization. Never cache authorization decisions or use Redis as authoritative spend/run state. Test Redis absent, corrupt entry, eviction and corpus changes. Owner CACHE/RAG; M4.

### AR-17 — Medium: SSE and telemetry can exhaust the system they observe

**Evidence:** T3 SSE and T5 OTel; plan stores ordered events but has no retention, slow-client or export failure controls.

**Impact:** Slow clients accumulate buffers; repeated reconnects hold DB connections; high-cardinality labels and full checkpoint traces grow indefinitely. Exporter failure can stall a run.

**Mitigation:** Persist bounded event summaries; page replay by event ID, cap concurrent streams/buffers and disconnect slow consumers with polling recovery. No DB transaction held for a stream lifetime. Drop expendable telemetry under bounded export queues while preserving authoritative audit records. Add oldest-job age, heartbeat age, stuck-run count, stage latency, DB pool wait, disk/checkpoint bytes, rejected jobs, ambiguous provider calls, reserved spend and citation failures. IDs belong in logs/spans, not metric labels. Owner API/OBS; M3-M4.

### AR-18 — High: retention and migrations can break reproducibility or resume

**Evidence:** Plan immutable snapshots/checkpoints but only production-stage retention/backup drills; no compatibility rule for code/schema/prompt changes during a paused run.

**Impact:** Unbounded old indexes/checkpoints fill disk; cleanup destroys citations; a new graph interprets an old checkpoint incorrectly; model/provider versions disappear.

**Mitigation:** Define bounded retention at MVP: active-run references pin data, completed citations retain canonical excerpts/provenance, unused derived indexes are removable. Block acceptance before low-disk threshold. Pin graph schema/code/config versions and refuse incompatible resume with an actionable status; drain runs before incompatible migration. Back up canonical DB and manifests, verify restore/rebuild, and record external model availability limitations. Never claim deterministic regeneration of hosted responses. Owner STORE/RUN/OPS; M1 policy, M4 drill.

### AR-19 — Medium: synthetic benchmark can reward leakage

**Evidence:** P5 fixed synthetic benchmark; plan proposes ten cases per family and one r17 main example; T2 evaluator-only labels.

**Impact:** Different seeds of the same template can leak lexical cause cues across splits. Runbooks or incident notes may contain future answers even when label files are isolated.

**Mitigation:** Split by scenario/template families within the five cause classes, vary incidental releases/timing/services, audit all runtime artifacts for answer leakage and enforce as-of availability. Freeze split/rubric before prompt tuning. Report per-family results and counts; 50 cases give a small estimate, not broad generalization. Keep 50 held-out as a recommendation, not a source mandate beyond its 50-total minimum. Owner DATA/EVAL; M1 design, M5 scoring.

### AR-20 — Medium: existing acceptance wording permits a misleading pass

**Evidence:** P5 aspirational percentages, T7 20+ unit tests; plan gates say 'measured p50/p95', 'no unbounded tasks' and 'all citations resolve' without workloads or assertions.

**Impact:** Tiny tests can satisfy count/coverage while recovery is broken. A slow or always-inconclusive system can pass process gates; selective citation inflates support.

**Mitigation:** Use the explicit gate matrix below. Record code coverage exclusions, denominators, missing citations, abstentions and errors. Publish actual latency instead of inventing an SLA, but require finite deadline/capacity/recovery invariants. Human semantic scoring and critical security/recovery integration tests cannot be replaced by unit count. Owner EVAL; all milestones.

### AR-21 — Medium: custom orchestration infrastructure duplicates the graph

**Evidence:** Plan adds jobs, leases, idempotency, events, reports, graph checkpoints and separate normalized claim/version entities around LangGraph.

**Impact:** A solo engineer can spend the schedule building a general workflow platform. Multiple state machines drift; duplicated evidence increases memory and maintenance.

**Mitigation:** Keep only durable admission, attempt ownership and terminal publication outside LangGraph. Use typed JSON report/claim/config snapshots where normalization adds no integrity benefit; keep IDs/FKs/unique constraints for actual references. Use one worker, one FIFO queue with bounded work, embedded index and one Redis cache. No generic scheduler, dynamic plugins, separate broker/vector service, agent swarm or distributed event bus. Owner architecture; M1-M3.

### AR-22 — Medium: the hardware and schedule cannot substantiate optional promises

**Evidence:** User hardware is 16 GB RAM/8 GB VRAM; P4 four-week proposal; T4 optional reranker, P5 optional local model; plan estimates 6-10 weeks without throughput data.

**Impact:** Concurrent local generation/embedding/reranking plus full stack is not a credible guaranteed fit. Production HA, broad vendor support and semantic correctness guarantees are neither scoped nor resourced. Hosted access, internet, model download, Docker virtualization and disk are hidden prerequisites.

**Mitigation:** Hosted generation, one small CPU embedding model, serial heavy jobs, synthetic domain and local deployment. Keep local LLM/reranker/cloud/multi-user/full spans out of committed MVP until separately validated; trace scope still needs explicit source reconciliation. Verify prerequisites in M1. Re-estimate after M1/M2 with actual memory, implementation pace and provider cost; neither four nor 6-10 weeks is a reliable commitment yet. Owner OPS/project owner.

## Simplest architecture preserving the documented MVP

Five Compose services: Next.js UI, FastAPI API, one worker from the same backend image, PostgreSQL and Redis. Worker owns LangGraph, one embedded Chroma index (still provisional), lexical retrieval and CPU embeddings. A hosted model is an external dependency. The evaluator is an on-demand command, not an always-on service. No vector server, broker or observability dashboard fleet. Retain the source's Redis/LangGraph/Next.js choices; removing them would require a source change rather than being presented as equivalent compliance.

API validates/authenticates, persists bounded canonical inputs and jobs, reads reports and serves SSE. Worker claims one job, runs the fixed bounded graph or ingestion, and publishes results. PostgreSQL owns accepted inputs/facts/citations/run outcomes; vector and lexical indexes are rebuildable. Redis can fail without losing work. Initial heavy jobs are serialized; two independent read tools may run concurrently within a run. All model calls use one configured adapter and persistent budget accounting.

Keep process separation because HTTP acceptance/SSE must survive a busy or restarting worker. Keep persistent checkpoints because FR-11 requires resume. Keep exact canonical evidence because FR-07 requires stable citations. Accept single-host downtime because the source asks for a local Compose demo, not HA. Recovery is essential; redundant services on the same laptop are not.

Full distributed spans, multi-user authorization, arbitrary document parsers, automatic provider failover and production deployment are not silently added. Start with bounded UTF-8 JSONL and plain-text/Markdown documents; format narrowing is a proposal to resolve the unspecified upload contract, not a new source restriction already approved.

## Concrete replacement acceptance gates (REC)

Numerical values below are proposed test inputs/default caps, not source SLAs or measured capacity. M1 may adjust them with rationale before implementation. No live calls are authorized by this document.

| Gate / milestone | Reproducible adversarial test and pass condition | Findings |
|---|---|---|
| GATE-A M1 durable acceptance | Kill API after 202 before worker claim; restart and process identical durable input. Every accepted ID remains queryable; one same-key result; changed body conflicts; malformed rows have bounded redacted error records | 01,02,07 |
| GATE-B M1/M3 state ownership | Inject crash before/after claim, evidence write, checkpoint and report publication. Pause old worker through takeover. Exactly one canonical terminal report; no stale generation changes data; recovered state truthful; ambiguous paid call visible and not auto-reissued | 03,04,05 |
| GATE-C M2 corpus integrity | Crash both sides of active-pointer commit; corrupt/remove an index file; reindex during a run. Each run sees one valid manifest, or explicit retrieval failure; old citation bytes/hashes stay unchanged | 06,07,15 |
| GATE-D M1/M3 security | Attempt write SQL, extra tool, shell/URL invocation, forbidden ID/SSE, cross-origin mutation, script/remote-image payload and sentinel-secret exfiltration. Zero disallowed operations or leaked sentinels in defined corpus; genuine evidence still readable | 08-12 |
| GATE-E M1/M3 admission and cost | Proposed initial caps: 1 heavy job active, 10 waiting jobs, 5 MiB canonical upload, 64 KiB log line, 2 concurrent read tools. The next excess request is rejected before 202. Run deadline 120 s, 5 s SQL timeout, <=8 tool calls, <=4 total generation HTTP attempts including retries, <=8,000 input and <=1,000 output tokens per call. Paid work additionally requires configured currency cap and reservation; no inferred budget | 05,13,14 |
| GATE-F M4 bounded operation | Replay fixed 100,000-log/1,000-chunk fixture; 30 repeated identical arrival schedules in warm/cold profiles, 1 and 4 concurrent clients, with fake provider first. Report acceptance/queue/run latency, errors and peak memory. Worker concurrency/queue/pool/input/deadline caps hold, no OOM, no orphan jobs, queues drain after arrivals stop. Release memory returns within a declared pre-test tolerance after repeated batches; any resource-driven profile change documented | 13,14,16,20 |
| GATE-G M4 dependency failure | Kill DB, worker, Redis and telemetry destination separately; provider times out or returns rate limits. DB outage refuses acceptance; Redis/telemetry loss preserves durable outcomes within bounded waits; on DB recovery no acknowledged job disappears. Slow SSE client cannot block worker; reconnect/poll recovers canonical status | 01,16,17 |
| GATE-H M4 restore/retention | Restore backup into empty volumes; compare canonical counts/hashes/reports/citations; rebuild index. Document backup point and elapsed recovery. Delete only unpinned derived generations; active-run evidence preserved. Incompatible checkpoint resume is refused with explanation | 18 |
| GATE-I M5 benchmark | Frozen disjoint tuning/held-out cases across five families, identical baseline/agent inputs, human claim audit including uncited substantive claims, declared hit@5 versus set-recall semantics, per-case errors/abstentions, cost basis and measured latency. Source aspirational goals remain goals; missed goals require explicit release review; safety/citation-integrity failures block release | 12,19,20 |

GATE-E limits include time spent waiting/retrying within the active execution deadline; maximum queue age is separately proposed as 30 minutes, then visible EXPIRED job outcome rather than disappearing work. Input exceeding canonical size or per-line bounds is rejected with a documented validation status. Provider uncertainty still cannot guarantee billing exactly matches local estimates. GATE-F is a bounded local workload, not evidence of production scalability. Hosted runs occur later within an approved budget.

## Planning changes and sequencing

Changes were explained to the user before editing PLANS.md. This review updates proposals, not implementation authorization. M1 now includes durable input acceptance, minimal worker ownership/recovery, auth boundary, redaction, admission limits and dataset publication contracts. M2 includes crash-safe index publication. M3 includes finalization reconciliation, semantic-support negatives, safe rendering and cost controls. M4 deepens fault/load testing and adds an MVP backup/restore drill. M5 retains the source benchmark and deliverables with stronger scoring definitions.

The project should start with M1 after approval. Do not defer the architecture of durability/auth/budgets to a reliability phase after creating incompatible interfaces. Keep the baseline source requirements and task IDs; add testable review gates rather than inflate service count.

## External implementation references checked

PostgreSQL documents queue-like use of `SKIP LOCKED`, with limitations; it is not a full reliable queue or a general consistent-read mechanism. Our admission/fencing/reconciliation protocol remains application design work. [PostgreSQL SELECT](https://www.postgresql.org/docs/current/sql-select.html).

LangGraph distinguishes checkpointed graph state from application data, and its Functional API documents that unfinished tasks may execute again on resume. Neither establishes atomicity with our report records or an external provider. [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence), [official Functional API source](https://github.com/langchain-ai/docs/blob/main/src/oss/langgraph/functional-api.mdx). Verify exact APIs against pinned versions before implementation; no package version was selected here.
