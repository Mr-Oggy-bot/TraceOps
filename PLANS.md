# TraceOps engineering design and delivery plan

Status, 14 November 2026: **M1 implemented and verified, awaiting user review.** Environment-secret single-user sessions and trace_id-linked logs were approved. The real PostgreSQL/API/worker checks passed; later architecture remains planned. See [implementation evidence](docs/M1_IMPLEMENTATION.md) and [frozen M1 contracts](docs/API_M1.md). Source obligations/gaps remain in [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md).

Adversarial review amendment, 11 November 2026: [docs/ARCHITECTURE_REVIEW.md](docs/ARCHITECTURE_REVIEW.md) records 22 findings, evidence, severity, mitigation and GATE-A through GATE-I. Proposed changes were explained before this update. The review's explicit gate contracts supplement the milestone table below and supersede weaker wording about durable acceptance, state ownership, security timing and recovery. They remain recommendations; no implementation approval is implied.

## Architecture

The documents specify a modular monolith: Next.js/TypeScript UI, FastAPI API, LangGraph orchestrator, fixed read-only SQL/log/deployment tools, hybrid runbook retrieval, PostgreSQL, one persisted vector index, Redis, provider-neutral hosted inference, OpenTelemetry and an isolated evaluator. Keep these logical modules in one backend codebase. Do not turn each tool into a microservice.

Recommended deployment completion: five Compose services (UI, API, one worker, PostgreSQL, Redis). API and worker use the same backend image. PostgreSQL holds bounded canonical accepted inputs, jobs, run outcomes, checkpoints, ordered progress events and audit records. The worker alone loads the embedded vector/lexical index and embedding model; it serializes ingestion and investigation jobs initially. Atomic claims and attempt generations reject stale writes; Redis is a disposable cache. No separate broker, vector server, generic scheduling framework or always-on evaluator is needed. This resolves unspecified source boundaries without claiming that a job row alone guarantees recovery.

```mermaid
flowchart TD
    U[Next.js incident and investigation UI] -->|authenticated HTTP and SSE| A[FastAPI validation and lifecycle]
    A -->|application role| P[(PostgreSQL jobs, runs, evidence, facts)]
    P -->|durable job claim| W[Bounded backend worker]
    W --> G[LangGraph checkpointed workflow]
    G --> T[Allowlisted typed evidence tools]
    T -->|read-only evidence role| P
    T --> R[Hybrid runbook retrieval]
    R --> V[(One persisted vector index and lexical snapshot)]
    R --> C[(Redis versioned cache)]
    G --> L[Configured provider adapter]
    G -->|verified report, events and checkpoints| P
    I[Ingestion and redaction module] --> P
    I --> V
    W --> I
    E[Offline evaluator] -->|same questions and configurations| A
    H[Evaluator-only ground truth] --> E
    A --> O[OpenTelemetry and redacted JSON logs]
    W --> O
```

The worker receives only a validated run configuration. Model-selected tool names and arguments must pass server schemas and access policy. Tools do not expose the application's write connection, provider secrets, file paths, arbitrary URLs or shell access. Runtime output persistence is trusted application code outside tool capabilities. Generator/evaluator labels never enter runtime mounts or tool schemas.

## Decision register

`Source` means dictated or permitted by the documents. Future `REC` choices remain proposed. Implemented M1 decisions are concretely recorded in docs/API_M1.md and verified in docs/M1_IMPLEMENTATION.md; those supersede the initial unresolved M1 details in this historical decision register. M2 model/vector choices remain open. No approval implies an unmeasured compatibility claim.

| Decision | Basis and proposed resolution | Status / validation |
|---|---|---|
| AD-01 Modular service | Source T2 §§1-2. Shared Python backend, separate logical modules; same image for API/worker | Source stack; process split REC |
| AD-02 Single vector backend | Source leaves FAISS/Chroma open. REC: embedded persisted Chroma in Linux worker, CPU embeddings, one index owner, metadata in PostgreSQL | Proposed. Validate existing dependency compatibility and memory before selection is final; FAISS only by replacement, never simultaneous maintenance |
| AD-03 Inference | Source T6 hosted adapter, P5 budget/performance choice open. REC: hosted generation default, deterministic fake adapter for tests, no local LLM in initial critical path | Provider/model/budget unresolved; use measured bake-off later, no provider SDK/version selected now |
| AD-04 Embeddings | Source one configured model with dimensions/version. REC: small CPU embedding model, batched bounded ingestion; no reranker initially | Exact model/license/download size unresolved; selection gate M2 |
| AD-05 Durable execution | Source requires 202 jobs/checkpoints/resume. REC: Postgres job ledger, lease/attempt fields, one worker initially, LangGraph Postgres checkpoints | Checkpoint package/schema compatibility must be verified at implementation; durable events and idempotency tests required |
| AD-06 SQL permissions | Source fixed queries/read-only tools. REC: migrator, ingestion/control, worker-state and evidence-reader roles; evidence role SELECT only on approved views | No tools may access control-plane write credentials; enforce with DB grants and module tests |
| AD-07 Evidence lifetime | Source exact citations and versions. REC: immutable source versions/excerpts, source hashes and offsets, report-to-evidence membership, retained historical snapshots | Retention/deletion policy open before real data |
| AD-08 Authentication | Source JWT/session required. REC: single-user local session, protected lifecycle/evidence/ingest/evaluation endpoints, loopback ports by default | Issuance/bootstrap/session transport to freeze M1; multi-user identity/RBAC deferred |
| AD-09 Cache | Source Redis and version-aware invalidation. REC: cache only embeddings/retrieval initially; include scope/dataset/corpus/index/model/filter versions, TTL per class | TTLs measured/configured M4; recorded answer replays labeled and excluded from live evaluation |
| AD-10 Windows runtime | User hardware constraint. REC: PowerShell entry points and Docker Desktop Linux containers/WSL2 if available; no native CUDA dependency in MVP | Prerequisites unverified; installation remains prohibited until approval |
| AD-11 Baseline and splits | Source 50+ labeled cases, held-out baseline comparison. REC: 50-case held-out benchmark, 10 per failure family, plus separate tuning fixtures | Stronger than source minimum; labels/splits frozen before tuning; more cases if confidence is poor |
| AD-12 Scheduling | Source four-week proposal. REC: gate-based 6-10 focused engineering weeks for validated release; vertical slice earlier | Estimate, not commitment; reassess after M1 and provider access |

## Data flow and storage completion

1. A deterministic generator emits versioned incident/deployment/log manifests and separate evaluator-only causes/relevance labels. Pin generator seed/version and hash inputs. Use opaque scenario IDs. Generate payment/checkout incidents across the five source failure families.
2. Ingestion authenticates and checks limits/schema/UTC/source IDs, redacts sensitive fields, and atomically persists bounded canonical input, input hash, rejection summary, idempotency record and job before 202. Temporary upload paths are not accepted durable inputs. The worker persists valid rows and publishes an immutable READY dataset version with accepted/rejected counts. Same source ID with conflicting content is an explicit conflict, never silent replacement. Reject excess capacity before acceptance. GATE-A tests crash recovery immediately after 202.
3. Documents retain original version/checksum and a canonical redacted text representation. Heading-aware chunks carry offsets into that exact representation and ingestion timestamp; original-to-cleaned mapping is required if original text is retained. Do not claim offsets into an altered source without a map.
4. The worker creates an immutable staged corpus/index generation with vector/lexical files and a validated hash/configuration manifest. Durable files must exist before a guarded PostgreSQL transaction changes the active pointer; no distributed atomic transaction is assumed. Startup verifies referenced manifests. An investigation pins one READY dataset and corpus generation; source facts cannot mutate under that version. Keep active generations pinned and historical citations resolvable from canonical DB excerpts even when unneeded derived indexes are removed. GATE-C tests both sides of pointer publication.
5. Starting an investigation freezes dataset/corpus/model/prompt/tool/config versions and budget. Worker scopes time/service/release; evidence tools issue fixed parameterized queries through the reader role and retrieve vector/lexical candidates. Fuse with RRF, oversample and apply source-specified filters. Benchmark whether prefiltering is necessary before changing that design.
6. Normalize/deduplicate evidence with stable IDs, immutable source/version references, timestamps, source offsets, query provenance and redacted excerpts. SQL aggregates need query identifier, bound parameters, contributing record IDs or result snapshot and dataset version so a citation can be inspected after data changes.
7. Synthesis produces structured claims mapped to evidence IDs/spans, alternatives, unknowns, timeline and verification actions. Deterministic checks prove source existence, version/membership, scope and excerpt integrity. Support checks and contradiction handling are separate from referential validity; human audit measures the remaining semantic risk. Unsupported claims are removed or run becomes inconclusive.
8. Jobs own admission/attempt scheduling; LangGraph owns resumable graph position; investigation/report records own client-visible terminal outcomes. Atomically finalize report, evidence links, quality flags, terminal state and completion event under a unique finalization key/current attempt generation. Checkpoints may commit separately; recovery reconciles an already-finalized report instead of rerunning generation. Events are bounded projections. UI uses escaped evidence and sanitized Markdown with no raw HTML/automatic remote images, consumes authenticated status/SSE and opens authorized references. SSE disconnect does not cancel accepted work. Feedback remains separate from benchmark labels.

Source T3's nine tables are minimum concepts, not sufficient DDL. Recommended additions: incident ended_at and impacted-service relation; service on log records; document ingestion timestamp; chunk heading/token count/start/end offsets/document version; dataset manifests and immutable index manifests; claim/evidence associations; tool result summaries/errors/version; report/config/version snapshots; ingestion jobs/rejections; idempotency records; ordered run events; worker leases/checkpoints; auth ownership/session fields; evaluation runs/results accessible only through evaluator publication. Whether checkpoints use library-owned tables must be documented, avoiding two competing run-state authorities.

Full distributed spans are unresolved. Initial recommendation is trace_id-linked logs only; accepting this explicitly limits the broad source trace language. Do not present this as complete distributed tracing ingestion.

## API and lifecycle completion

Retain all nine TDR routes verbatim (see requirements inventory). Proposed additions are contracts to review, not already implemented endpoints:

| Proposed interface | Purpose / acceptance contract |
|---|---|
| GET /api/v1/jobs/{id} | Poll accepted ingestion; queued/running/succeeded/partial/failed, counts and bounded rejection detail |
| POST /api/v1/investigations/{id}/resume | Owner-authorized resume from persisted checkpoint under same version snapshot; explicit conflict if not resumable |
| GET /api/v1/health | Minimal health without secrets; readiness must distinguish DB/index availability |
| Session bootstrap/logout interfaces | Establish protected local session; exact mechanism frozen in M1 |
| Export endpoint (M6) | Completed report Markdown/PDF only; no export of labels or secrets |

Seed deployments/incidents and launch evaluation through CLI initially; do not silently invent public ingestion/evaluation-start APIs. Cancellation endpoint is a decision item rather than an automatic FR-11 requirement; interruption can initially mean worker crash/restart plus explicit resume.

M1 contract review must fix: enum/types and nested report/claim schemas; UTC interval semantics; cursor pagination; bounded options; structured error envelope/correlation ID; unknown versus forbidden IDs; same-key/same-body replay and same-key/different-body conflict; feedback `notes` -> stored `comment`; owner checks on every ID route; SSE event ID/sequence/reconnect retention/heartbeat; upload content types and rejection summaries. Recommend half-open time intervals and opaque IDs, explicitly documented as choices.

Model the source states with durable transitions and one active attempt per run. Proposed terminal statuses: DONE, INCONCLUSIVE, PARTIAL, FAILED. Restart a crashed in-flight attempt only after lease expiry; track attempts and provider request IDs. Database transaction/unique-key boundaries prevent duplicate local records. Exactly-once hosted model billing is not guaranteed after a crash between provider response and checkpoint; record this risk rather than promising impossible external exactly-once execution.

Lease expiry also requires stale-writer fencing: a new attempt increments generation, all application writes/publication check it, and checkpoint namespaces isolate attempts. Recovery uses the recorded checkpoint from the prior attempt and refuses incompatible graph/config versions. External paid requests require persisted intent and cost reservation; ambiguous outcomes remain charged against budget and are not automatically redispatched. SDK/workflow retries have one owner and share the same deadline/attempt budget. See AR-03 through AR-05; local finalization guarantees do not imply exactly-once provider billing.

Before any usable ingestion/API flow, establish single-user session bootstrap, loopback-only published ports, private DB/Redis, origin/Host and CSRF policy as applicable, and per-resource authorization including SSE. Source/raw rejected payloads must not enter logs, telemetry or checkpoints. Credentials shared within a worker process provide capability discipline, not a sandbox against arbitrary code execution. Do not introduce executable third-party tools.

Failure behavior: timeout retries use bounded jitter within run deadline; index missing returns actionable setup failure; conflicting evidence remains visible; unsupported citations cannot reach rendered report. A whole PostgreSQL outage removes SQL/log access and durable state, so a durable partial response may be impossible; return an honest service error and recover from committed checkpoint after restoration. Do not fabricate a persisted successful run using transient evidence.

## Proposed repository structure

Only memory/reconnaissance artifacts are created now. This is a future layout, based on TDR p5-p6; source PDFs stay at their current root paths.

```text
TraceOps/
  AGENTS.md  PLANS.md  TASKS.md  README.md
  TraceOps_AI_PDR.pdf  TraceOps_AI_TDR.pdf
  backend/
    app/
      api/ schemas/ db/ ingestion/ agents/ tools/ retrieval/
      providers/ jobs/ auth/ telemetry/
    tests/unit/ integration/ security/ e2e/
    pyproject.toml  <one selected dependency lockfile>
  frontend/
    src/app/ components/ lib/
    <package manifest and one lockfile>
  data/
    generators/ fixtures/ runbooks/ labels/
  eval/
    benchmarks/ baselines/ reports/ rubrics/
  infrastructure/
    docker-compose.yml  migrations/
  scripts/
    dev.ps1  seed.ps1  test.ps1  evaluate.ps1
  docs/
    REQUIREMENTS.md  decisions/ api/ security/ operations/
  .env.example  .gitignore  Makefile
  tmp/pdfs/  # local reconnaissance evidence; exclude generated binaries from future git
```

Labels live in the evaluator workspace only; directory proximity does not authorize runtime mounting. Use narrow Docker build contexts/copy rules. `Makefile` follows the source layout; PowerShell wrappers provide equivalent Windows workflows without making GNU Make a Windows prerequisite. Keep secret examples empty/placeholders. Select lock tooling and exact versions only after approval and compatibility review.

## Dependencies and critical path

Logical dependencies: typed contracts + deterministic fixture schema -> migrations/roles/ingestion/search -> immutable evidence and chunks -> hybrid retrieval + citation resolver -> orchestrated grounded report -> UI vertical slice -> durable recovery/cache/auth/performance -> frozen baseline/agent benchmark -> clean release.

External prerequisites to verify after approval: Windows virtualization/WSL2 and Docker availability, disk capacity, container memory settings, outbound provider policy, inference budget/credentials, embedding model license/download and dependency compatibility. No exact versions or availability are asserted. Provider adapter/fakes allow foundation work without generation credentials. Paid live quality evaluation depends on provider access; data foundations do not.

Planned dependency families: FastAPI/Pydantic/async DB SQLAlchemy + PostgreSQL driver/migrations; LangGraph and a compatible checkpoint store; Chroma (proposed), one embedding model runtime and a lexical implementation; Redis client; provider adapter; OpenTelemetry; pytest/coverage; Next.js/React/TypeScript with UI tests. Avoid a heavyweight reranker, GPU framework, Ragas, dedicated queue broker and observability dashboard stack until needed. Pin transitive-compatible versions at installation time; this design does not substitute for compatibility testing.

## Windows and hardware budget (REC, unmeasured)

Target: Windows, RTX 4060 with 8 GB VRAM, 16 GB system RAM. No GPU requirement for default MVP. Hosted generation avoids sharing limited VRAM with embedding/reranking; small CPU embeddings run in batches. Do not load an LLM, embedding model and cross-encoder on the GPU together by default.

Initial planning envelope: reserve about 6-8 GB RAM for Windows, browser/editor and headroom; aim for 6-8 GB total container use, with explicit caps revised after measurement. Within that envelope budget roughly 1-1.5 GB PostgreSQL, <=256 MB Redis with eviction policy, 2-3 GB API/worker/index/embedding combined, 1-1.5 GB production UI/build workload plus overhead. These approximate ranges are not guarantees and their upper bounds should not run simultaneously without profiling. Serialize frontend builds, bulk embedding and benchmark runs if peak memory approaches host limits. Record private bytes/RSS, container memory, disk use and GPU peak where relevant.

Start with one active investigation, at most two concurrent evidence tool calls, one embedding batch, and no reranker. These are proposed conservative defaults, not PDF constants; tune under measured load. Use bounded dataset batches and small fixtures, Docker named volumes for PostgreSQL/index, avoid high-churn index writes in the OneDrive workspace, and use Linux container paths internally. Quote Windows paths with spaces. Do not move the user's repository or PDFs automatically. Check OneDrive/file locking and Docker bind-mount performance before attributing slowdowns to inference.

Optional local inference is a later experiment. Quantization reduces weight storage but KV cache, context length and runtime overhead still consume VRAM/RAM. 8 GB does not guarantee any chosen model/context will fit or meet quality goals. Select model and context only with a measured fit/latency/support benchmark; serialize GPU workloads and retain an explicit unavailable-provider state.

## Milestones, dependencies and acceptance

Source schedule: PDR week 1 data, week 2 retrieval/agents, week 3 reliability, week 4 validation/demo; TDR lists corresponding gates. Recommended schedule below separates retrieval and UI integration to reduce hidden dependencies. Approximate total: 6-10 focused weeks, with overlap only where dependencies allow. These durations are planning estimates, not source requirements or promises.

| Milestone | Scope / depends on | Testable exit criteria | Estimate |
|---|---|---|---|
| M0 Design approval | Current artifacts | All 12 pages reviewed; requirements mapped; unresolved decisions explicit; user approves next implementation scope | Complete except approval |
| M1 Data foundation | M0 | Typed contracts, migrations, health; deterministic checkout fixtures and separate labels; valid import persists, invalid rows reported; UTC/filter/stable-ID tests; reader writes denied; 20+ meaningful unit tests plus persistence/privilege integration checks; API examples and PowerShell test/seed commands | 1-2 weeks |
| M2 Retrieval and evidence | M1 provenance | Versioned runbooks/notes; configured chunk size/overlap; exact offsets/excerpts; one persisted embedding model/index; vector+lexical+RRF+filters; index reload and corpus-change tests; manually labeled retrieval set and Recall@5 report; no dead references after reindex | ~1 week |
| M3 Investigation vertical slice | M1 + M2 | LangGraph states and budgets; four allowlisted tools; report/claim evidence mapping, alternatives/unknowns/inconclusive; model/prompt/tool versions; stored traces/usage; protected session boundary; UI incident -> running -> report -> evidence with feedback; no ground truth in runtime; critical endpoint tests/examples; keyboard smoke | 1-2 weeks |
| M4 Reliability and measurement | M3 | Crash/restart/resume without duplicate local effects; idempotency conflicts tested; bounded timeout/retries/rate limits; cache version invalidation and TTL; SSE reconnect; negative auth/ownership, injection/redaction/egress/SQL tests all pass; provider/DB/index failures truthful; measured concurrent warm/cold p50/p95 and peak memory; no unbounded tasks | 1-2 weeks |
| M5 Validation and local release | M4 + frozen labels | 50+ cases/five families, tuning disjoint from held-out; retrieval-only baseline and agent same inputs; accuracy/Recall@5/support/coverage/latency/cost published with denominators and failures; safety suite 100% passes; evaluation UI/JSON+Markdown; clean Compose seed/test/demo reproduction on Windows; README, docs, 3-minute video | 1-2 weeks |
| M6 Production preparation / optional export | M5 + separate scope approval | P2 Markdown/PDF export if selected; production threat model, auth/authorization, backup/restore, retention, resource/cost/load budgets, deployment rollback, secrets/TLS/egress controls verified in staging before any public release | Separately estimated |

M3 is a demonstrable vertical slice, not completion of every MVP screen or P1 requirement. Recommended initial MVP release is M5: all P0 plus source-promised evaluation view, P1 cache/comparison/recovery and local reproducibility. Defer FR-12 P2, generalized observability connectors, full distributed-span storage, multi-tenancy, reranking, local LLM and GCP. Any deferral of the source's broad trace intent requires explicit acceptance of G-03.

Quality targets >=75% top-1, >=85% Recall@5, >=95% citation support and >=80% API coverage are aspirational source targets. Publish achieved values; do not redefine them as already passing. Release review should explicitly accept shortfalls or require improvement. Safety-suite failures and unresolved/dead citations block the proposed release. Test count does not substitute for coverage or semantic support.

## Evaluation protocol (REC details completing source)

Freeze generator, manifests, labels, relevance judgments, split and rubric before prompt tuning. Recommended 50 held-out cases plus separate tuning cases; failure-family stratification and cause-independent IDs prevent trivial leakage. Use identical questions, corpus versions and allowed data for retrieval-only assistant and agent. Declare baseline context budget and model parity; disable SQL/deployment tools only in baseline. Record system/prompt/tool/model/embedding/index/config/code versions, seed, request IDs and input hashes.

Top-1 rubric must define acceptable root causes and partial answers; on answerable incidents, abstention counts as a top-1 miss. Add a separate ambiguous/insufficient-evidence set for abstention and contradiction handling. For Recall@5, declare whether measuring any relevant hit (PDR wording) or set recall when multiple relevant chunks exist; report both if appropriate rather than silently changing denominator. Also report MRR or nDCG as a secondary measure. Audit claims including unsupported claims with missing citations so selective citation cannot inflate quality; report citation coverage separately from support rate. Human audit needs a written rubric and adjudication for disagreements.

Report warm/cold API/full-run p50/p95, sample counts, concurrency, fixture sizes, provider variability, token/call counts, cache ratio, cost basis/date and peak memory. Redacted captured responses support replay but must be labeled; do not mix replay timing/cost with live measurements. No finite adversarial suite proves universal injection immunity. Document generator realism limits and observed failure categories: retrieval miss, tool/scope error, unsupported synthesis, contradiction failure, timeout/budget, citation mismatch and label ambiguity.

## Production path and remaining risks

Production readiness is additional work, not a property of a successful synthetic demo. Before real incident data or a public endpoint: decide identity provider, authorization/ownership and tenant isolation if needed; redact before all external calls; define authorized data and retention/deletion; TLS/secrets rotation/egress enforcement; dependency and container security review; least-privilege grants; rate and cost limits; durable queue capacity and run reconciliation; migration rollback, backup/restore drills including DB/index snapshot consistency; SSE/proxy behavior; operational alerts/runbooks, measured capacity/SLOs and deployment rollback. GCP deployment follows local verification only; no cloud topology or spend is approved now.

Primary risks and owners: grounding/citation semantics (RUN/EVAL); synthetic leakage/weak generalization (DATA/EVAL); resource exhaustion/OneDrive volume behavior (OPS); provider cost/network instability (RUN/OBS); DB/index/checkpoint consistency (STORE/RAG); insufficient authentication/egress policy (API/OPS); split/label ambiguity (EVAL); underestimated solo schedule (project plan). Gates M1-M5 expose these with reproducible tests, not assurances.

Open decisions before relevant work: provider budget and permitted data transmission; embedding model; final vector choice; input formats and fixture sizes; trace scope; schema/API completions; checkpoint integration and job ownership; auth bootstrap; claim verification rubric; benchmark split; retention and cancellation semantics. M1 can proceed without provider selection after scope approval; M2/M3 cannot finalize model-specific behavior without those decisions.

M1 data foundation is now verified: trustworthy inputs, safe query boundaries and stable citations precede model behavior. Recommended next milestone is M2 Retrieval and Evidence after user review; embedding model/vector-store decisions remain unresolved for M2 and do not block completed M1.

## Adversarial review milestone amendments

These additions are part of the current proposed gates, not optional production polish:

| Milestone | Required amendment | Review evidence |
|---|---|---|
| M1 | Durable canonical input with 202, minimal worker claim/generation recovery, auth/redaction boundary, immutable dataset publication, admission limits, declared retention and state ownership. Process-crash foundation tests run now; do not defer the persistence contract to M4 | AR-01-09, AR-11, AR-13; GATE-A/B/D/E |
| M2 | Hash-verified staged corpus generation and DB pointer protocol; bounded retrieval candidate count and selective-filter tests; embedding/index only in worker | AR-06/07/14/15; GATE-C |
| M3 | Graph/checkpoint reconciliation and fenced finalization; persisted monetary reservations and ambiguous-call policy; safe content rendering; claim-support negative cases; bounded SSE | AR-03-05, AR-09-13/17; GATE-B/D/E |
| M4 | Expanded crash/load tests, cache/exporter outage, stale attempt recovery, slow SSE clients; backup/restore into empty volumes and version-incompatible resume; storage cleanup respects active references | AR-01/04/14/16-18; GATE-F/G/H |
| M5 | Frozen template-disjoint benchmark; uncited-claim audit, human support rubric and per-family counts; no latency/coverage-only proxy for correctness | AR-12/19/20; GATE-I |

Initial test caps/workload are stated in review GATE-E/F (one heavy job, ten waiting jobs, bounded inputs, tool/provider calls and deadlines, fixed log/chunk volumes). They are unmeasured proposed configuration, not contractual SLA. Actual currency cap requires a user budget; lack of configuration blocks paid dispatch. Oldest queue age, lease age, rejected work, DB pool waits, disk/checkpoint growth, spend reservations and citation errors join normal latency/token telemetry.

Restore drills now belong to MVP. Single Windows host/DB failure remains an accepted local availability limitation: process crashes recover committed records; disk loss recovers only to a verified backup. Publish measured recovery time and backup age, not invented HA guarantees. Chroma remains provisional; changing vector implementation is not required to fix ownership/consistency. Typed report/config JSON can reduce extra tables while preserving referenced evidence integrity. Revised schedule remains an estimate to revisit after M1/M2 measurements.
