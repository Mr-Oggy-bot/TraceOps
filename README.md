# TraceOps

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25717112.svg)](https://doi.org/10.5281/zenodo.25717112)

## [Try the Interactive Playground](https://mr-oggy-bot.github.io/TraceOps/)

Explore two recorded investigations, inspect the evidence behind each quotation and decide whether the available records support a root-cause conclusion.

The browser playground uses recorded synthetic data. No login, Docker, live backend or AI model is needed. To run the full application and produce fresh reports, use [the local Docker demo](docs/DEMO.md).

[![Checkout incident timeline and service counts in the TraceOps playground](playground/preview.png)](https://mr-oggy-bot.github.io/TraceOps/)

**Investigate a checkout incident. Inspect the records behind each quotation.**

A release went out two minutes before the checkout incident began. Did the release cause the incident? In the bundled demo, TraceOps shows the deployment and quotes a handler failure and a successful request. The timing alone leaves the cause unverified.

The v0.1.0 Developer Preview uses synthetic data and a deterministic offline adapter. You can inspect every quoted source and repeat the investigation without a paid model, account or GPU. [Apache-2.0](LICENSE) · [Contribution status](CONTRIBUTING.md) · [Demo guide](docs/DEMO.md) · [Roadmap](ROADMAP.md)

## Run two incidents locally with Docker

Use Python 3.12, Git and Docker with Compose v2 and Linux containers. The first build needs internet access for images, packages and the pinned CPU embedding model. Start Docker Desktop on Windows with WSL2, or use a local Linux Docker engine.

To try v0.1.0, use the tagged source on GitHub

```sh
git clone --branch v0.1.0 --single-branch https://github.com/Mr-Oggy-bot/TraceOps.git
cd TraceOps
python3 scripts/community.py demo
```

On Windows, replace the last line with `python scripts/community.py demo` or `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/community.ps1 demo`. If you already have a supplied preview checkout, skip cloning and run the last command from its root.

The command starts the stack, submits two synthetic incidents, verifies the quotes and exports two reports. The two status lines read

```text
2026-01-18T00:00:00Z DONE 12 incident logs (ERROR 6, INFO 6). 2 quotations.
2026-01-18T01:00:00Z INCONCLUSIVE 0 incident logs (none). 0 quotations.
```

At midnight UTC, checkout and payment each contribute three ERROR and three INFO records. The two quotations come from payment. The service breakdown covers all twelve eligible records.

Open [the local UI](http://127.0.0.1:18361/), enter only the `BOOTSTRAP_SECRET` value from `tmp/demo.env` and click **Investigate**. Choose **Inspect observation 1** to see the source. Switch to the 01:00 UTC incident and investigate again. Its deployment and runbook provide context, but there are no in-window logs to quote.

[View the actual first export](docs/examples/done.md) · [Compare the second](docs/examples/inconclusive.md) · [Check setup or stop services](docs/DEMO.md)

![The synthetic payment log with its release, timestamp, evidence ID and excerpt digest in TraceOps](docs/images/evidence.png)

## How it works

```mermaid
flowchart LR
  UI["Next.js UI"] --> API["FastAPI"]
  API --> DB[("PostgreSQL")]
  W["Python worker"] -->|claim jobs and publish reports| DB
  W --> G["LangGraph investigation"]
  G --> T["Four read-only tools"]
  T -->|facts and excerpts| DB
  T --> I["FAISS and ONNX CPU index"]
  W --> C["Redis cache"]
  G --> V["Quotation checks"]
  V --> W
```

1. **Collect.** Validate and redact JSONL logs, incident records, deployments and documents. PostgreSQL stores durable jobs, versioned facts and canonical excerpts. The worker builds a derived document index.
2. **Investigate.** Pin a dataset, document corpus and time range. Inspect aggregated counts, sampled logs, deployment history and hybrid runbook retrieval. The UI exposes progress and a tool trace.
3. **Verify.** Check evidence identity, scope, digest and literal quotation. The offline adapter counts all eligible logs across services in the selected incident and keeps the earliest and latest per severity. It quotes up to two examples, including the highest severity and a contrasting informational record when available. Shortened prefixes are marked. Open the source for full context. Its hypotheses remain unverified. Mixed severities warn against assuming every request failed.
4. **Review.** Inspect sources, submit feedback or download Markdown and PDF. `DONE` means the workflow finished with supported observations. Even entirely healthy logs can produce this status. `INCONCLUSIVE` means no observations qualified. Errors, rejected rows or removed claims can yield `PARTIAL`. A failed run can end in `FAILED`.

## Test and evaluate

```sh
python3 scripts/community.py stop
python3 scripts/community.py test
```

The test command builds images, checks TypeScript, runs Python tests against an isolated database and exercises the UI in Chromium. [Fast checks and review requirements](CONTRIBUTING.md) include a Docker-free foundation suite.

For a separate [six-case evaluation](docs/EVALUATION.md), start the demo and run `python3 scripts/community.py evaluate` before stopping it. Evaluation code compares retrieval-only and agent runs on synthetic inputs. Repeated runs measure consistency. First repetitions supply quality denominators. Citation resolution, exact quotations, human support and cause agreement answer different questions. [Method and limitations](docs/ENGINEERING.md)

## Limits and next work

- Interrupted investigations may resume within three attempts and a total 120-second execution window. An ambiguous external effect or exhausted budget can still end the run. See [API limits and states](docs/API.md).

- The offline adapter has no diagnostic model. Neither a matching quote nor a completed report proves root cause. Human review of claim support remains open. Diagnostic accuracy and usefulness have not been established.
- The demo is single-host, synthetic and loopback-only. Redaction is pattern-based. Keep production logs, credentials and customer data out. Hosted inference is disabled.
- Evaluation tools are experimental and separate from the demo. No benchmark archive or human-review material ships here.

Useful first contributions include keyboard testing, clearer trace displays and reproducible setup reports. Read [CONTRIBUTING](CONTRIBUTING.md), [security guidance](SECURITY.md) and [governance](GOVERNANCE.md) before sharing anything.

## License

TraceOps source and documentation are licensed under the [Apache License 2.0](LICENSE). [Third-party terms](THIRD_PARTY.md) apply to the software and model downloaded during setup. This preview distributes source only.
