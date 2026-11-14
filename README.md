# TraceOps

Evidence-grounded payment/checkout incident investigation. **M1 Data Foundation is implemented and verified locally as of 14 November 2026.** It includes typed validation, deterministic fixtures, PostgreSQL migrations/roles, authenticated durable ingestion, leased worker recovery, health/readiness and read-only evidence search. Retrieval, models, investigation reports and UI belong to later milestones.

Architecture and requirements: [PLANS.md](PLANS.md), [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md), [architecture review](docs/ARCHITECTURE_REVIEW.md). Current evidence and remaining gates: [M1 implementation notes](docs/M1_IMPLEMENTATION.md).

## Run the implemented tools on Windows

Requires Python 3.12 or later. These tools use only the standard library; no package installation, credentials, GPU or network is required. Run from the repository root:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/seed.ps1
```

The execution-policy option applies only to that PowerShell process. It does not change the user's persistent policy. Test script exit code is nonzero on failure. The seed command creates five synthetic incidents, five deployments and 60 logs in `data/generated/tuning-17`; evaluator-only ground truth goes to `data/labels/tuning-17`. Existing output is never overwritten. Select a new seed to produce a new directory:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/seed.ps1 -Seed 18
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/seed.ps1 -Seed 17 -Split heldout -CasesPerFamily 10
```

The second command generates 50 held-out fixture candidates, not a completed benchmark or measured evaluation. Templates differ between tuning and held-out, but semantic diversity is limited. Do not tune using held-out labels. Generated data and labels are excluded from version control. Future runtime containers must copy/mount only the runtime directory, never the evaluator directory or whole repository.

Equivalent Python commands without the wrappers:

```powershell
$env:PYTHONPATH = "$PWD/backend"
python -m unittest discover -s backend/tests -p test_foundation.py -v
python -m app.fixtures --seed 19 --split tuning --runtime-dir data/generated/tuning-19 --labels-dir data/labels/tuning-19
```

The generator prints structured JSON containing counts and configuration, not input payloads. Its manifest contains hashes of all runtime files and a deterministic dataset version. Files without a completed `manifest.json` are unpublished output from an interrupted generator and must not be imported.

## Application runtime status

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/preflight.ps1
```

Docker Desktop with Linux containers is required; host Python/pip is optional for the runtime. Dependencies are installed inside the image from `backend/requirements.lock`. The Docker helper resolves both PATH and the per-user Docker Desktop installation. Run from the repository root:

```powershell
# First setup only, when .env does not exist:
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/init.ps1
# Start/rebuild existing dev services and wait for readiness:
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev.ps1
# Authenticate, seed the database, inspect the completed job and incidents:
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/demo.ps1
# Complete real verification in a separate project/volume on port 18000:
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/verify.ps1
```

On this workspace `.env` is already initialized; skip init. It refuses overwrites. Preserve `.env` with the existing named volume; changing passwords there does not rotate existing PostgreSQL roles. No secrets are printed by setup/demo. Normal API: `http://127.0.0.1:8000/api/v1/health` and `/api/v1/ready`; API examples and limits: [docs/API_M1.md](docs/API_M1.md).

The dev stack uses `traceops-m1_postgres`; verification uses `traceops-m1-verify_postgres`. Verification intentionally terminates/restarts its own API/database and stops/restarts its own worker. It leaves volumes and data intact and never targets the dev project. Avoid running verification concurrently with another verification run. Neither script executes volume deletion. To stop the dev services without deleting data:

```powershell
. ./scripts/docker.ps1
& $DockerCli compose --env-file .env -f infrastructure/docker-compose.yml stop
```

Final observed verification: 61 unit/integration tests + 6 recovery tests + 4 container lifecycle assertions passed. Offline wrapper: 41 unit tests passed (a subset of the 61). See [M1 evidence](docs/M1_IMPLEMENTATION.md) for detailed assertions and limitations. M2 has not started.
