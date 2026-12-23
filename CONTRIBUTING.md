# Contributing to TraceOps

Start with a small, reproducible observation. The project is founder-maintained. Use synthetic reproductions and follow the private reporting policies for [security](SECURITY.md) and [conduct](CODE_OF_CONDUCT.md).

## Contribution terms

By intentionally submitting material for inclusion in TraceOps, you contribute it under the [Apache License 2.0](LICENSE), including its applicable patent grant. Confirm that you have authority to do so. Identify third-party material, its source, changes, terms and required notices before proposing its inclusion. Mark discussion-only material clearly. See [third-party terms](THIRD_PARTY.md).

## Find a task

Check [open issues](https://github.com/Mr-Oggy-bot/TraceOps/issues) and the [roadmap](ROADMAP.md). Search closed issues too. Comment with the change you intend to make and ask whether someone is already working on it. For new behavior, open a proposal describing the user, problem, boundaries, alternatives and testable outcome. Agree on protocol, schema, dependencies or architectural changes before implementation.

## Set up and navigate

Use Git, Python 3.12 and a local Linux Docker engine with Compose v2. Follow [the demo](docs/DEMO.md). Run `python scripts/community.py demo` from the root. On Linux use `python3`. Container builds install backend dependencies from the lock files and run `npm ci` inside the UI build. No host Node installation is required.

| Area | Start here |
| --- | --- |
| Records, JSONL and ingestion | `backend/app/schemas`, `backend/app/ingestion` |
| Retrieval, planning, citations, export | `backend/app/retrieval`, `backend/app/investigations` |
| Durable jobs, roles, database | `backend/app/worker.py`, `backend/migrations` |
| Next.js and browser tests | `frontend/app`, `frontend/tests` |
| Synthetic evaluator and review protocol | `eval` and `backend/app/evaluations` |
| Local tooling | `scripts/community.py`, `scripts/scenario.py`, `infrastructure/community.yml` |

## Make and verify a change

Fork the project. Branch from the updated default branch with `fix/short-description`, `docs/topic`, `test/area` or `feat/topic`. Keep each PR reviewable. For defects include the smallest failing example, its cause, the regression test and the result after the fix.

Run the fast checks from the repository root.

```sh
python3 scripts/check_docs.py
python3 scripts/test_community.py
python3 -m compileall -q backend eval scripts
PYTHONPATH=backend python3 -m unittest discover -s backend/tests -p test_foundation.py
git diff --check
```

PowerShell users can run `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test.ps1` for the foundation suite. Use `python` for the other Python commands. The link checker uses Git's tracked file list, so stage new documentation before checking.

For runtime changes run `python scripts/community.py test`, then `python scripts/community.py demo`. Include negative and recovery cases appropriate to the change. UI changes need keyboard and browser coverage. API changes need validation, authorization and persistence tests. Never run the database suites on a shared or demo database. Use `python scripts/community.py stop` after reviewing the demo.

## Protect evidence

Use synthetic examples only. Never submit logs from real users, credentials, reviewer identities, tokens, session recordings or private results. Treat retrieved content as untrusted. Keep ground truth away from runtime inputs, tool responses and prompts. Preserve citations, historical migrations, input identities, prior failures, labels, rubric versions and denominators. Propose benchmark changes separately with a protocol and evaluation plan. Do not tune against held-out results. Label machine judgments as provisional.

## Submit and review

Update docs and examples with behavior. Reconcile changed requirements, interfaces, task mapping and test cases together. Explain any data migration or compatibility impact. Fill in the PR template with exact commands, failures and omissions. Disclose AI-assisted code, prose or analysis, its scope and how you verified it. You are responsible for submitted material.

Before merge, the fast checks must pass. Packaged verification and both demo windows must also pass for changes beyond Markdown and documentation screenshots. The packaged command builds images and runs TypeScript, the production UI build, Python, integration, and Chromium checks. These are project expectations, independent of GitHub branch settings. The maintainer reviews scope, reproduction and evidence, may request revisions and makes the final decision. A green workflow cannot certify research or release acceptance. See [governance](GOVERNANCE.md) and [conduct](CODE_OF_CONDUCT.md).
