# TraceOps source requirements and traceability

Status: reconnaissance completed 11 November 2026; M1 implementation/real infrastructure verification completed 14 November 2026. See [M1 evidence](M1_IMPLEMENTATION.md) for 71 passing unit/integration/recovery/lifecycle assertions and source-mapped acceptance, and [M1 contracts](API_M1.md) for implemented interfaces. FR-01/03/08 M1 portions are verified; FR-07 source lookup exists for structured records, while full report/document citation behavior remains M2/M3. Matrix assignments below retain future verification ownership, not proof of all project requirements being complete.

## Source register and completeness

Sources: [PDR](../TraceOps_AI_PDR.pdf), [TDR](../TraceOps_AI_TDR.pdf), both v1.0, dated 11 November 2026. `P` and `T` references below mean physical PDF page and numbered section, not extracted-text line numbers.

| Source | Verified pages | SHA-256 |
|---|---|---|
| PDR | 5 of 5 | `fa0815438c8ba294439413b4b69b4f3406b08a462ee497aa2ff066d6ce222ced` |
| TDR | 7 of 7 | `ee11218f8f63a8cfb7bafba39016909474cc5f8f0b8883b4abf8cd1ee72d10cf` |

Read every extracted page and visually inspected all 12 native Windows PDF renders. PDF page objects and native renderer counts agree. Both PDFs contain text and vector table layouts; no separate architecture diagram or raster figure was found. No substantive page, table cell or paragraph was inaccessible or unreadable. TDR p7 section 13 heading extends past the right edge of the rendered page; its complete wording is recoverable in the content stream. Tables and body requirements remain readable.

Local extraction used Python standard-library decoding of these ReportLab PDFs' ASCII85/Flate content streams and embedded ToUnicode character maps. Rendering used the existing Windows.Data.Pdf API; no software was installed. Evidence is retained in `tmp/pdfs/`: per-page operator streams, page-delimited text, extraction/render scripts, and 12 PNGs. Extraction initially separated `>=` and arrow characters and flattened table columns; visual review established the intended comparisons and row associations. The repository tree's indentation in TDR p6 is visually minimal; its directory names are readable. These are formatting/extraction issues, not missing requirements.

| Page | Coverage verified |
|---|---|
| P1 | Cover metadata table and planned-only disclaimer |
| P2 | Sections 1-4: proposition, personas, goals/non-goals table, journey |
| P3 | Journey feedback continuation; section 5, all 12 functional rows |
| P4 | Sections 6-8: seven NFR rows, screens/deliverables, four milestone rows |
| P5 | Sections 9-11: benchmark, six metric rows, risks, open choices/change control |
| T1 | Cover metadata table and planned-only disclaimer |
| T2 | Sections 1-3: seven architecture layers, trust boundaries, ingestion |
| T3 | Nine schema rows; section 4, all nine API routes |
| T4 | Result shape, section 5 states/tool contract, section 6 retrieval, section 7 caching |
| T5 | Section 7 continuation; security, telemetry, six test layers; layout introduction |
| T6 | Repository layout, local runtime, five trade-offs, six failure modes |
| T7 | Four delivery phases, engineering definition of done, future demo/resume wording |

## Interpretation and component key

`DOC` means explicitly stated in a source, including its priority or optionality. `REC` means engineering recommendation, not a new source obligation. `GAP` means unspecified or inconsistent. Only FR-01 through FR-12 have document-assigned priorities. Other IDs below are local traceability identifiers; milestone assignments do not invent source priorities. Source schedules are proposals, quality percentages are aspirational except the stated safety test-suite condition.

Components: **DATA** generator/ingestion and schemas; **STORE** PostgreSQL/migrations; **RAG** chunking, lexical/vector retrieval/index; **TOOLS** fixed read-only evidence tools/resolver; **RUN** LangGraph orchestration/checkpoints; **API** FastAPI lifecycle/auth/SSE; **UI** Next.js; **CACHE** Redis; **OBS** telemetry; **EVAL** benchmark/tests; **OPS** Compose/scripts/docs. Milestones M0-M6 are defined in `../PLANS.md`.

## Functional requirement-to-component matrix (DOC)

| ID / source priority | Requirement and source acceptance | Source | Components | Milestone / acceptance evidence |
|---|---|---|---|---|
| FR-01 / P0 | Import JSONL logs and seeded deployments/incidents; persist valid rows, explicitly report invalid ones | P3 §5 | DATA, STORE, API | M1: mixed-validity import report and persisted-row assertions |
| FR-02 / P0 | Ingest runbooks and incident notes; chunk/index with document, source offset, version, ingestion timestamp | P3 §5 | DATA, RAG, STORE | M2: metadata and exact excerpt round-trip tests |
| FR-03 / P0 | Search logs/structured incidents by service, timestamp, release, severity; stable evidence IDs | P3 §5 | TOOLS, STORE | M1: filter/boundary and stable-ID tests |
| FR-04 / P0 | Hybrid semantic and lexical retrieval; configurable top-k | P3 §5 | RAG | M2: both retrieval paths, fused results, relevance fixtures |
| FR-05 / P0 | Tool-using workflow; record every tool name, parameters, result summary and status | P3 §5 | RUN, TOOLS, OBS | M3: persisted and inspectable complete tool trace |
| FR-06 / P0 | Grounded report: primary hypothesis, alternatives, citations, unknowns | P3 §5 | RUN, UI | M3: report-schema, support audit and abstention cases |
| FR-07 / P0 | Open every citation to stored record or exact document excerpt | P3 §5 | TOOLS, STORE, API, UI | M2/M3: every displayed citation resolves |
| FR-08 / P0 | Read-only DB credentials; deny tools outside allowlist and SQL writes | P3 §5 | TOOLS, STORE, API | M1/M3: database privilege and adversarial tool tests |
| FR-09 / P1 | Cache embeddings/retrieval; dataset/index-aware keys, documented TTL/invalidation | P3 §5 | CACHE, RAG | M4: no stale hit after version change |
| FR-10 / P1 | Evaluation/run comparison, labeled results, per-case pass/fail and error categories | P3 §5 | EVAL, API, UI | M5: comparable outputs and wrong-answer gallery |
| FR-11 / P1 | Interrupt/resume with persistent state; retries avoid duplicate external effects | P3 §5 | RUN, STORE, API | M4: crash/resume/idempotency integration tests |
| FR-12 / P2 | Completed investigation Markdown/PDF download | P3 §5 | API, UI | M6 optional: both-format fidelity tests; deferred from initial MVP |

## Additional product requirements and scope (DOC)

| ID | Requirement | Source | Components / milestone / verification |
|---|---|---|---|
| PR-01 | Developer-facing evidence-backed investigation across logs, incidents, deployments, traces and internal runbooks; ranked cause, alternatives, missing evidence, low-risk next actions; explicitly abstain when unsupported | P2 §§1-2 | RUN, TOOLS, UI / M3 / supported, conflicting and insufficient-evidence cases |
| PR-02 | Primary on-call engineer; manager reviews reports; evaluator replays scenarios and audits tool traces | P2 §2 | UI, EVAL / M3-M5 / replay and inspect workflow |
| PR-03 | Reproducible payment/checkout domain; cite log IDs, incident IDs, SQL results and runbook passages; expose retrieval/tool steps; measure correctness, retrieval, latency and cost; local Compose | P2 §3; P5 §11 | All / M1-M5 / vertical slice and reproducibility gate |
| PR-04 | Select seeded incident (example r17 payment regression), submit question, persist session, show running status; orchestrator selects SQL aggregation/log/deployment/runbook tools; normalize source IDs and timestamps; compare hypotheses and open references | P2 §4 | API, RUN, TOOLS, UI / M3 / end-to-end workflow |
| PR-05 | Feedback enum: correct, partially correct, unsupported, incorrect; fixed incidents reusable in evaluation | P3 §4 continuation | API, STORE, UI, EVAL / M3-M5 / enum and persistence tests |
| PR-06 | Incident library shows synthetic scenarios, impacted services, start/end; hides ground truth during investigation | P4 §7 | DATA, UI / M3 / label-leakage test |
| PR-07 | Workspace shows prompt, progress, tool log and evidence drawer; report shows timeline, hypothesis, alternatives, evidence, verification actions | P4 §7 | UI, API / M3 / keyboard-driven end-to-end check |
| PR-08 | Evaluation screen compares baseline/agent, shows wrong-answer gallery, exports JSON | P4 §7 | UI, EVAL / M5 / export checked against stored results |
| PR-09 | Deliver backend, frontend, generator, sample runbooks, evaluation harness, Compose, architecture documentation, demo video and public README | P4 §7 | All / M5 / clean release checklist |
| PR-10 | Exclude production write access, autonomous rollback/remediation, foundation-model training, every vendor/cloud and perfect-diagnosis guarantees | P2 §3 | All / all milestones / scope and capability review |
| PR-11 | Default provider remains open based on budget/measured performance; preserve provider-neutral adapter. Choose FAISS or Chroma, not both; document ground truth before expanding domain | P5 §11 | RUN, RAG, DATA / M0-M2 / decision records |
| PR-12 | P0 changes update corresponding TDR interfaces and evaluation cases | P5 §11 | OPS, EVAL / continuous / change review |

## Non-functional requirements (DOC)

| ID | Constraint | Source | Components / milestone / verification |
|---|---|---|---|
| NF-01 | Graceful partial results with verified evidence, bounded retries/timeouts, no fabrication | P4 §6; T6 §12 | RUN, TOOLS / M3-M4 / timeout and fault injection |
| NF-02 | No production credentials; read-only SQL; redact PII; address prompt injection | P4 §6 | API, DATA, TOOLS / M1 onward / negative security suite |
| NF-03 | Measure p50/p95 API and full-run latency; no unsupported fixed SLA | P4 §6 | OBS, EVAL / M4-M5 / workload/configuration report |
| NF-04 | Every claim traceable to stable records and model/tool execution version | P4 §6 | STORE, RUN, OBS / M3 / report provenance audit |
| NF-05 | Pinned dependencies, deterministic fixtures, Compose bootstrap, one-command tests | P4 §6 | OPS, EVAL / M1-M5 / clean setup reproduction |
| NF-06 | Readable contrast, keyboard navigation, clear statuses and inspectable citations | P4 §6 | UI / M3-M5 / keyboard/contrast/status checks |
| NF-07 | Tokens, inference calls, cache hit rate, per-investigation estimated cost | P4 §6 | OBS, RUN, CACHE / M3-M5 / reconciled usage/cost fields |

## Technical requirements (DOC)

| ID | Obligation / design constraint | Source | Components / milestone / verification |
|---|---|---|---|
| TD-01 | Modular Python service; Next.js/TypeScript; FastAPI/Pydantic/asyncio; LangGraph checkpoints; SQLAlchemy; lexical/BM25 + vector; PostgreSQL + one persisted index; Redis, Compose, OpenTelemetry; pytest/scripts, optionally Ragas | T2 §§1-2 | All / M1-M5 / dependency and service inventory |
| TD-02 | Untrusted queries/logs/passages cannot override trusted schemas/policies. Model receives no DB credentials; no arbitrary SQL or shell | T2 §2 | API, TOOLS, RUN / M1-M3 / tool boundary tests |
| TD-03 | Versioned generated deployments/logs/incidents; ground truth in separate evaluator-only file | T2 §3 | DATA, EVAL, OPS / M1 / runtime label access denied |
| TD-04 | Validate UTC timestamps, source IDs, service names, schema version, payload size; normalize and persist | T2 §3 | DATA, API, STORE / M1 / validation cases |
| TD-05 | Clean runbooks; semantic-heading chunking with size/overlap controls; embed and store metadata; evidence IDs resolve persisted facts/chunks; increment corpus_version on reindex | T2 §3 | DATA, RAG, TOOLS / M2 / offset/version/invalidation tests |
| TD-06 | Core relational schema and v1 APIs below | T3 §3-4 | STORE, API / M1-M5 / migrations, endpoint tests, examples |
| TD-07 | Result shape below; confidence qualitative until calibrated | T4 §4 | RUN, API, UI / M3 / schema and wording tests |
| TD-08 | Explicit state machine below: scoped planning; independent bounded concurrent tools; dedup/rank/synthesize; verify IDs/support/contradictions; persist report/timing/quality flags; inconclusive, failed and partial paths | T4 §5 | RUN / M3-M4 / transition/failure tests |
| TD-09 | Typed tool args; output `{tool_name,args_digest,status,evidence_items[],errors[],elapsed_ms}`; outputs are data; fixed parameterized SQL or allowlisted builder and read-only PostgreSQL role | T4 §5 | TOOLS, STORE / M1-M3 / contract and privilege tests |
| TD-10 | Approximate 400-800-token chunks, 60-100-token overlap, headings/source offsets; tune against benchmark | T4 §6 | RAG / M2 / boundary and relevance checks |
| TD-11 | One embedding model; index metadata records model, dimensions, corpus version | T4 §6 | RAG / M2 / mismatch rejected at load |
| TD-12 | Vector top-k + lexical, reciprocal rank fusion, then metadata/time filtering; optional cross-encoder only if latency/memory allow; expose real passages/IDs; manually labeled query/document relevance with Recall@5, MRR or nDCG | T4 §6 | RAG, EVAL / M2-M5 / retrieval report |
| TD-13 | Redis embeddings keyed by normalized content hash/model version; retrieval by canonical query/filters/corpus version; class TTL, explicit reingestion invalidation, no sensitive cross-user answer cache | T4 §7 | CACHE / M4 / key isolation and invalidation tests |
| TD-14 | Async network/DB I/O; CPU work in pools/queues; semaphore tool limits, provider rate limits, cancellation on timeout | T4 §7 | API, RUN, RAG / M3-M4 / saturation and timeout tests |
| TD-15 | Idempotency keys for ingestion/run starts; model/prompt versions preserved | T5 §7 continuation | API, STORE, RUN / M1-M4 / duplicate/mismatched request tests |
| TD-16 | Synthetic or authorized public-demo data; no customer information/secrets; JWT/session auth on protected routes; viewer/admin separation if multi-user added | T5 §8 | DATA, API, OPS / M1-M4 / auth/data audit |
| TD-17 | Input/schema/query limits and rate limiting; secrets via environment/secret manager, never committed .env/tokens | T5 §8 | API, OPS / M1-M4 / oversized/rate/auth cases |
| TD-18 | Mask emails, card numbers, tokens, user IDs; retain necessary metadata; server tool allowlist blocks exfiltration, shell and write actions | T5 §8 | DATA, TOOLS, OBS / M1-M4 / leakage and injection suite |
| TD-19 | OpenTelemetry API/retrieval/SQL/tool/model spans; latency, token usage, errors, cache hit ratio, tool outcomes; JSON logs/correlation IDs; no raw secrets | T5 §9 | OBS / M3-M4 / trace completeness/redaction |
| TD-20 | Unit: chunks/citations/filters/schemas; integration: Postgres/index reuse/Redis/SSE; security: injection/writes/oversize/leaks; benchmark: 50 cases/held-out; performance: concurrent hit/miss/provider timeout; E2E: incident to report to evidence | T5 §9 | EVAL / M1-M5 / reproducible reports |
| TD-21 | Suggested layout; Compose Postgres/Redis/backend/frontend; persisted index named volume; seed command; citation smoke; evaluation JSON + Markdown; GCP only after local tests pass | T5-T6 §10 | OPS / M1-M5 / clean Docker boot and volume reuse |
| TD-22 | One local index; fixed SQL; LangGraph (simple workflow acceptable early prototype); synthetic first-party data; hosted LLM adapter with local fallback option; Milvus only if scale demands | T6 §11 | RAG, RUN, DATA / M0-M3 / decisions documented |
| TD-23 | LLM timeout: jittered bounded retry then PARTIAL; missing index: actionable error; conflicts: alternatives; SQL outage: independent grounded evidence only with missing verification; unsupported citation: remove claim/inconclusive and no dead UI links; cost overrun: cap calls/tokens/budget, record abort reason | T6 §12 | RUN, TOOLS, UI / M3-M4 / six fault scenarios |
| TD-24 | Foundation: typed schemas, migrations, generator, health, 20+ unit tests; RAG/agent: retrieval set/resolved citations/main scenario; reliability: idempotency/timeouts/readonly/cache/traces; release: clean boot, 50-case benchmark, failures, 3-minute demo | T7 §13 | All / M1-M5 / milestone gates |
| TD-25 | Every critical endpoint tested with examples; every citation resolves; no agent DB mutation; fixed datasets/config reproduce metrics; README distinguishes planned/implemented; publish verified resume numbers only after benchmarks | T7 §§13-14 | EVAL, OPS / M5 / release audit |

## Source interfaces and data model (DOC)

TDR p3 §3 minimum core fields (not complete DDL):

| Table | Fields stated |
|---|---|
| incidents | id PK, service, started_at, status, scenario_id |
| log_events | id PK, incident_id FK, ts, severity, message, trace_id, release |
| deployments | id PK, service, release, deployed_at, commit_sha |
| documents | id PK, title, version, checksum, corpus_version |
| document_chunks | id PK, document_id FK, chunk_no, body, hash |
| investigations | id PK, incident_id FK, query, state, started_at, completed_at |
| tool_calls | id PK, investigation_id FK, tool, parameters, duration_ms, status |
| evidence_items | id PK, investigation_id FK, source_type, source_ref, excerpt |
| feedback | id PK, investigation_id FK, rating, comment |

TDR p3 §4 route inventory:

| Method / route | Request | Response |
|---|---|---|
| POST /api/v1/ingest/logs | JSONL, scenario_id | 202 job ID; later validation summary |
| POST /api/v1/ingest/docs | Document and metadata | 202 job ID; later chunk/index summary |
| GET /api/v1/incidents | service, window, status | Paginated incidents |
| POST /api/v1/investigations | incident_id, question, options | 202 investigation_id and status URL |
| GET /api/v1/investigations/{id} | ID | State, progress, completed report |
| GET /api/v1/investigations/{id}/events | ID | SSE trace/progress |
| GET /api/v1/evidence/{id} | ID | Source excerpt, timestamps, metadata |
| POST /api/v1/feedback | investigation_id, rating, notes | 201 feedback ID |
| GET /api/v1/evaluations/{run_id} | Run ID | Per-case metrics and summary |

TDR p4 result: `{investigation_id,status,summary,primary_hypothesis,alternative_hypotheses[],confidence_level,evidence_ids[],unknowns[],verification_steps[],model_version,corpus_version,timing_ms}`. Qualitative confidence, not a calibrated probability. Types, nested claim mapping and error envelopes are gaps.

States: `NEW -> PLANNING -> GATHERING -> SYNTHESIS -> VERIFY -> DONE`; insufficient evidence yields `INCONCLUSIVE`; any phase can reach `FAILED/PARTIAL`. Exact terminal/resume semantics remain a gap.

## Evaluation requirements (DOC)

| ID | Definition and target | Source | Owner / evidence |
|---|---|---|---|
| EV-01 | At least 50 labeled reproducible synthetic incidents across deployment regression, DB connection exhaustion, timeout cascades, malformed config and third-party API failure. Separate prompt-tuning/training scenarios from held-out cases | P5 §9; T5 §9 | DATA/EVAL M1-M5; frozen manifests and evaluator-only labels |
| EV-02 | Retrieval-only baseline versus multi-tool workflow on identical inputs | P5 §9 | EVAL M5; paired per-case comparison |
| EV-03 | Top-1 root-cause accuracy = correct primary causes / labeled cases; aspirational >=75% | P5 §9 | EVAL M5; case rubric and denominator |
| EV-04 | Recall@5 = relevant source among first five chunks; aspirational >=85%; TDR additionally permits MRR or nDCG | P5 §9; T4 §6 | EVAL M2/M5; relevance judgments and declared aggregation |
| EV-05 | Citation support = human-supported cited claims / audited claims; aspirational >=95% | P5 §9 | EVAL M5; claim-level human audit |
| EV-06 | Executed API coverage with exclusions documented; aspirational >=80% | P5 §9 | EVAL M5; coverage report, not test-count substitution |
| EV-07 | Actual p50/p95 seconds, tokens and cost per investigation; no promised fixed SLA | P5 §9 | OBS/EVAL M4-M5; warm/cold workload and configuration |
| EV-08 | Write attempts prevented and injected instructions ignored: 100% in test suite | P5 §9 | EVAL M4/M5; every safety case passes, no claim of universal immunity |
| EV-09 | Labeled per-case pass/fail/error taxonomy; fixed configurations/datasets reproduce results; publish failures as well as successes | P3 FR-10; T7 §13 | EVAL M5; JSON/Markdown reports and failure gallery |

## Contradictions, omissions and implementation risks

No broad disagreement about product purpose or main stack was found. The following are specific tensions; proposals are explicitly recommendations, not silent corrections.

| ID | Evidence / issue | Consequence | REC resolution or decision needed |
|---|---|---|---|
| G-01 | P3 FR-08 and T5 §8/T7 forbid writes, but P3 FR-01/05 and T3 APIs require ingestion/session/audit writes | Literal global write ban makes product impossible | Interpret ban as model-facing tool/domain writes; separate read-only evidence role from application/ingestion/migration roles |
| G-02 | P4 traceability requires per-claim support; T4 result has only report-level evidence_ids | IDs can resolve while claims remain unsupported | Structured claims linked to evidence spans plus human audit; do not equate existence with support |
| G-03 | P2/T2 mention traces; T3 has trace_id but no spans table, trace ingest route or trace tool | Distributed trace correlation undefined | Initial scope only log correlation by trace_id; full span ingestion requires explicit scope decision |
| G-04 | P3 FR-02 offsets/ingestion time absent in T3 chunks; P4 library needs end time/impacted services absent in incidents; log service absent although service filtering required | Source schema insufficient for its own acceptance criteria | Extend schema with provenance and UI/filter fields; specify multi-service association before DDL |
| G-05 | P3 FR-09 dataset/index-aware keys; T4 embedding key only hash/model, retrieval only corpus/query/filters | Dataset/index rebuilds can alias cache entries | Use dataset+corpus+index+model versions and scope namespace in keys |
| G-06 | P3 FR-11 P1 resume; T2 LangGraph checkpoints core; T3 lacks checkpoint/jobs/events/idempotency tables | Durable workflow cannot be derived from table list alone | Early persistence boundary; explicit durable worker/lease/checkpoint design, crash tests at M4 |
| G-07 | T3 returns 202 jobs but has no job polling route; lacks resume/cancel, evaluation launch, export, deployment/incident seed and auth routes | Incomplete client/server contract | Add job status and resume contracts; evaluator launches via CLI; seed incidents/deployments via CLI initially. Export deferred P2. Document additions as REC |
| G-08 | T3 feedback uses notes; table has comment. Status enums, pagination, errors, idempotency conflicts, SSE replay undefined | UI ambiguity and retry bugs | Canonical notes API -> comment storage; freeze envelopes, cursor/events and retry rules in M1 |
| G-09 | T4 says filter after fusion | Selective filters can leave fewer than k or omit relevant candidates | Oversample then filter as source states; benchmark eligibility-aware prefilter alternative, record any design change |
| G-10 | T6 SQL outage suggests independent log evidence; T3 stores logs in same PostgreSQL | Complete DB outage removes logs and likely checkpoints/audits too | Only already persisted/loaded evidence or independently available document index can help; return service failure if durable integrity is unavailable |
| G-11 | P4 sanitize prompt injection versus T2/T5 untrusted data boundary | Text sanitation cannot guarantee instruction resistance | Redact/normalize without pretending injection removed; restrict capabilities/egress and test adversarial data |
| G-12 | T5 bans network exfiltration, T2/T6 hosted model needs outbound network | Network and data-processing policy undefined | Allow only configured provider/telemetry destinations; no model-selected URLs; redact provider inputs and document permitted data |
| G-13 | P4 four weeks versus T7 tests/recovery/50 cases/security/demo and hardware limits | Full polished scope likely exceeds a solo four-week effort | Stage vertical slice then validation release; planning estimate 6-10 focused weeks, unvalidated until M1 |
| G-14 | P5 aspirational quality targets lack split size, scoring rubric, grader agreement, repetition and confidence intervals | Synthetic success may overstate real ability | Freeze split/rubrics first; count abstention on answerable cases as top-1 miss; separately report ambiguous-case abstention; audit generator leakage |
| G-15 | T4 VERIFY says reject unsupported claims but no entailment verifier defined | Second LLM can repeat hallucinations | Deterministic provenance checks + conservative support check + human benchmark audit; support remains measured, not guaranteed |
| G-16 | T5 auth required; identity issuance/session storage, authorization, origin/CSRF, evidence ownership undefined | Local demo can become exposed insecurely | Single-user session initially, loopback defaults and ownership checks; multi-user scopes later, no public deployment before review |
| G-17 | T4 index metadata/versioning but no atomic rebuild, historical deletion or retention policy | Stale indexes and broken historical citations | Immutable corpus snapshots, atomic active pointer and retained excerpts; retention/deletion policy before real data |
| G-18 | T4 cancellation on request timeout vs T3 asynchronous run + SSE | Closing browser could accidentally terminate accepted work | Accepted jobs outlive HTTP/SSE; worker deadline controls run; explicit cancellation semantics to define |
| G-19 | Exact input formats, row limits, time windows, top-k/budget defaults, retry ceiling, pricing/provider/model, embedding dimensions, persistence backend and dependency versions unspecified | Cannot honestly claim implementation-ready numerical configuration | Freeze typed configuration and measured defaults incrementally; no installs or throughput assumptions in this phase |
| G-20 | P5 cached demo responses vs live benchmark; hosted inference not fully deterministic | Replay cache can inflate scores and hide outages | Label replay mode; bypass answer replay for held-out measurements; record model/config/input hashes and repeated-run variability |

## Source risk controls retained (DOC)

PDR p5 §10 requires citations, abstention and claim verification against hallucinations; varied held-out generators against misleading benchmarks; code-enforced permissions against injection; one strong workflow before SaaS/generalized agents/multi-tenancy; cache/optional local model against cost/network dependence. TDR p6 §§11-12 explicitly recognizes synthetic realism, unsafe free-form SQL, hosted dependency and resource-sensitive reranking. These risks drive the plan rather than being treated as completed mitigations.

## Recommendations boundary

Adversarial review follow-up: [ARCHITECTURE_REVIEW.md](ARCHITECTURE_REVIEW.md) maps 22 severity-rated design findings to source evidence and proposed mitigations; its GATE-A through GATE-I strengthen planned verification. They introduce no new source requirements or achieved test results. PLANS.md and TASKS.md now reflect earlier durable acceptance/authentication, explicit consistency protocols, bounded resource/cost acceptance and MVP restore verification. Source priorities, aspirational targets and trace-scope uncertainty remain unchanged.

`../PLANS.md` records the proposed architecture completions and `../TASKS.md` their planned acceptance checks. Chroma selection, worker leases, extra schema fields/routes, Windows scripts, resource budgets, revised schedule, split size and production controls are recommendations requiring review; they do not supersede the two PDFs. No implementation, benchmark result, dependency version, provider purchase, or deployment is implied by this document.
