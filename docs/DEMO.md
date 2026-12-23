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

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Cannot connect to Docker | Start the Linux engine and wait for `docker info`. Use a local context. |
| Image build stalls or fails | Check registry, npm, PyPI and Chroma model archive access. The first build downloads dependencies. Keep checksum verification enabled. |
| Address overlap or port in use | Before starting, choose unused private /24 networks via `DEMO_SUBNET` and `DEMO_UI_SUBNET` or set `DEMO_UI_PORT`. Defaults use project-specific subnets in 10.234 and 10.235 and ports 18361 for demo and 18363 for tests. Keep overrides consistent for the project. |
| UI unavailable | Run `status`. A migration exiting 0 is normal. Check [health](http://127.0.0.1:18361/api/v1/health) and [readiness](http://127.0.0.1:18361/api/v1/ready). The historical health field says M1. Readiness checks database access. Neither proves worker progress. |
| Missing report or HTTP 429 | Check worker status. Let the rate window elapse before retrying. A failed job can replay its saved failure. Preserve it and reproduce in a fresh checkout. |
| Sign-in fails | Use this checkout's `tmp/demo.env`. An existing root `.env` belongs to older scripts. Do not regenerate passwords for populated volumes. |

PowerShell example for a busy port: `$env:DEMO_UI_PORT='18461'`. On Linux use `export DEMO_UI_PORT=18461`. Use the printed URL. The UI proxies `/api/v1` on the same port. Only the UI publishes a host port. Never paste environment files, full Compose configuration or authorization headers into issues.
