# Run the checkout demonstration

Use this checkout with Python 3.12 on PATH and a local Docker engine running Linux containers. Run `docker compose version` and `docker info` if the CLI is on PATH. The launcher also detects the per-user Docker Desktop install on Windows. On Linux or WSL2, use `python3` in place of `python` and enable Docker integration for the distribution. No host pip or npm install is required.

| From the repository root | Effect |
| --- | --- |
| `python scripts/community.py demo` | Build, migrate, start, seed and run both investigations |
| `python scripts/community.py status` | List containers, including the completed migration |
| `python scripts/community.py stop` | Stop this checkout's demo, preserving its database and index |
| `python scripts/community.py test` | Build a fresh verification project and stop it on completion |

The Windows compatibility commands `scripts/dev.ps1` and `scripts/demo.ps1` both start and seed this demo. All launch paths use `infrastructure/community.yml`. Image names include the project name. Use a fresh checkout for clean data. Stop the demo before starting the packaged test. Leave several GiB of host memory free and monitor it during builds and tests.

PowerShell also accepts `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/community.ps1 demo`. Substitute `status`, `stop` or `test` as needed. The wrapper uses the same Python launcher.

### WSL2 without Docker integration

If Ubuntu only finds the Docker Desktop Windows shim on PATH, use the Linux Docker CLI with integration enabled. Alternatively, from a Windows-hosted checkout under `/mnt/c`, run `powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/community.ps1 demo` in your WSL shell. This launches the Windows stack. Use the same wrapper for `status` and `stop`. Keep one launcher per checkout so the project name and credentials stay paired.

## Follow the evidence

1. Wait for both terminal lines. Reports are in `tmp/done.md` and `tmp/inconclusive.md`. The demo reuses stable request keys, so rerunning the command in the same checkout returns the saved investigations. Each interactive UI investigation creates a new run.
2. Open [TraceOps](http://127.0.0.1:18361/) and sign in with the value after `BOOTSTRAP_SECRET=` in `tmp/demo.env`. Keep that file private. Leave the question as supplied.
3. Investigate **00:00 UTC**. Open **Tool trace**, then **Inspect observation 1** and **Source metadata**. Compare timestamp, release, severity and excerpt to the report. Check both observations and the unknowns. Look for 12 incident logs around r17. Checkout and payment each have three ERROR and three INFO records. Four records are sampled, two per severity. Both quoted records come from payment.
4. Select **01:00 UTC**. Investigate again. The same runbook is available, but this window contains no logs. Verify **INCONCLUSIVE** and inspect **All evidence and versions**. Download either format. Sign out before sharing your screen.
5. Run `python scripts/community.py stop`. Preserve the generated credentials with the named volumes. Stopped test projects also retain volumes. Each test run consumes additional disk space.

[First report](images/done.png) · [Inconclusive report](images/inconclusive.png) · [Recorded exports](examples/done.md) · [Presentation scripts](WALKTHROUGH.md)

## Check health, readiness and worker progress

With the demo running, call both probes. Neither needs a session. Change the port if you set `DEMO_UI_PORT`.

```sh
curl -i http://127.0.0.1:18361/api/v1/health
curl -i http://127.0.0.1:18361/api/v1/ready
```

```powershell
Invoke-RestMethod http://127.0.0.1:18361/api/v1/health
Invoke-RestMethod http://127.0.0.1:18361/api/v1/ready
```

| Probe | Success body | What HTTP 200 means |
| --- | --- | --- |
| `/health` (liveness) | `{"status":"alive","milestone":"M1"}` | The API process answered. It does not touch the database. `M1` is a historical label, not the current version. |
| `/ready` (readiness) | `{"status":"ready","schema_version":1}` | The API could read the `jobs` table with its API role and the `incidents` table with its reader role at that moment. Empty tables also pass. |

When a database read fails, `/ready` returns an error code instead, normally with HTTP 503, while `/health` can still return 200. `curl -i` shows the status and body. `Invoke-RestMethod` reports an error.

Compose runs `/ready` inside the API container and starts the UI once it passes. `python scripts/community.py status` shows the result as `healthy` or `unhealthy`. This gates startup only. A later failure changes the status but does not restart the API or stop the UI.

Readiness does not check the worker, Redis or the retrieval index. Jobs can be accepted and stay queued while `/ready` returns 200. To confirm that the worker is progressing, follow an investigation:

1. Start one in the UI and note the ID after **Run**. The accepted response gives its `status_url` as `/api/v1/investigations/{id}`.
2. Watch **Investigation progress**, or poll `status_url` with a session's bearer token as the [example client](../scripts/scenario.py) does. Continue until `state` is `DONE`, `INCONCLUSIVE`, `PARTIAL` or `FAILED`. Quick runs can finish before you see an intermediate state.
3. Open **Tool trace**, or read `traces` in the response. Each entry gives a tool's name, status and elapsed time. A run that stays in `NEW` with no traces suggests that the worker is stopped or busy with another job.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Cannot connect to Docker | Start the Linux engine and wait for `docker info`. Use a local context. |
| Image build stalls or fails | Check registry, npm, PyPI and Chroma model archive access. The first build downloads dependencies. Keep checksum verification enabled. |
| Address overlap or port in use | Before starting, choose unused private /24 networks via `DEMO_SUBNET` and `DEMO_UI_SUBNET` or set `DEMO_UI_PORT`. Defaults use project-specific subnets in 10.234 and 10.235 and ports 18361 for demo and 18363 for tests. Keep overrides consistent for the project. |
| UI unavailable | Run `status`. A migration exiting 0 is normal. The UI starts only after the API container is healthy. If the API is unhealthy, check that the database is running. Then [run both probes](#check-health-readiness-and-worker-progress). |
| Missing report or HTTP 429 | Check worker status. Let the rate window elapse before retrying. A failed job can replay its saved failure. Preserve it and reproduce in a fresh checkout. |
| Sign-in fails | Use this checkout's `tmp/demo.env`. An existing root `.env` belongs to older scripts. Do not regenerate passwords for populated volumes. |

PowerShell example for a busy port: `$env:DEMO_UI_PORT='18461'`. On Linux use `export DEMO_UI_PORT=18461`. Use the printed URL. The UI proxies `/api/v1` on the same port. Only the UI publishes a host port. Never paste environment files, full Compose configuration or authorization headers into issues.
