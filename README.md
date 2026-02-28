# HarnessHub

HarnessHub v0.1 scaffold with federated harness intent files and an artifact generator.

Canonical harness contract files:

- `harness/system.yaml` (system/module topology + dependency policy)
- `harness/rules.global.yaml` (global governance/rules policy)
- `harness/workflows/execution.yaml` (required execution workflow contract)
- `harness/modules/*/module.yaml` (module-level intent, scope, dependencies)

Backward-compatible aliases are still accepted if present:

- `harness/architecture.yaml` (alias for `system.yaml`)
- `harness/rules.yaml` (alias for `rules.global.yaml`)
- `harness/intent.yaml` (legacy single-file module intent fallback)

## Project bootstrap and stack hygiene profile

HarnessHub now supports project bootstrap metadata to make new projects first-class:

- `harness/project.yaml` (project identity + runtime/package manager profile)
- `harness/system.yaml` `projectProfile` and `hygienePolicy` sections

Use thin CLI init to bootstrap:

```bash
.venv/bin/python scripts/hh.py init --local \
  --name "My Service" \
  --backend python-fastapi \
  --frontend javascript-vite \
  --pm-backend pip \
  --pm-frontend npm
```

This writes/updates:

- `harness/project.yaml`
- `harness/system.yaml` (`projectProfile`, `hygienePolicy`)

Prompt-driven scaffold generation (uses OpenAI API to generate system, rules, and modules step-by-step):

```bash
.venv/bin/python scripts/hh.py init \
  --name "My Service" \
  --description "Build a B2B SaaS for invoice automation with API backend, worker queue, and admin dashboard"
```

Project and harness state persistence:

- HarnessHub now stores project profile and full harness snapshots in Postgres JSONB tables:
  - `projects`
  - `project_snapshots`
- Each init/bootstrap call persists:
  - `harness/project.yaml`
  - `harness/system.yaml`
  - `harness/rules.global.yaml`
  - `harness/workflows/execution.yaml`
  - `harness/modules/*/module.yaml`

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Clone-time governance enforcement

HarnessHub now hard-enforces governance bootstrap on every execution. A cloned repo must include:

- `harness/system.yaml`
- `harness/rules.global.yaml`
- `AGENTS.md`
- `.cursor/rules/harness-only-execution.mdc`

If any are missing, execution manifest creation fails and runtime execution is blocked.

## Generate artifacts from intent files

```bash
.venv/bin/python scripts/generate_harness_artifacts.py \
  --repo-root . \
  --commit-sha abc123 \
  --changed-files "services/auth/login.py,services/task-dag/engine.py"
```

Equivalent via thin CLI:

```bash
.venv/bin/python scripts/hh.py generate --local --commit-sha abc123 --changed-files services/auth/login.py
```

Generated files:

- `harness/generated/SystemGraph.json`
- `harness/generated/ImpactMap.json`
- `harness/generated/TaskDAG.json`
- `harness/state/SystemState.json`
- `harness/state/TaskRuns.jsonl`
- `harness/state/FlowTelemetry.jsonl`
- `harness/state/BuildActivityReport.json`

## OpenAI-assisted task hints (optional)

If `OPENAI_API_KEY` is set, the generator calls the OpenAI Responses API to produce better task titles/goals/acceptance criteria for impacted modules.

```bash
export OPENAI_API_KEY="..."
export OPENAI_MODEL="gpt-4.1-mini"
.venv/bin/python scripts/generate_harness_artifacts.py --repo-root .
```

To force deterministic-only mode:

```bash
.venv/bin/python scripts/generate_harness_artifacts.py --repo-root . --no-openai
```

## Visual dashboard (Vite + Mermaid)

The visual module lives in `apps/visual-dashboard` and renders:

- `harness/generated/SystemGraph.json`
- `harness/generated/TaskDAG.json`
- `harness/state/SystemState.json`

Run in two steps:

```bash
# 1) refresh artifacts
.venv/bin/python scripts/generate_harness_artifacts.py --repo-root .

# 2) run visual dashboard
cd apps/visual-dashboard
npm install
npm run dev
```

Then open the local Vite URL and use **Refresh Artifacts** after regenerating harness outputs.

## Control plane API (auth + harness runtime)

Start backend:

```bash
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn backend.app.main:app --reload --port 8000
```

Backend capabilities:

- Postgres-backed auth (`/api/auth/register`, `/api/auth/login`, `/api/auth/me`)
- Harness generation trigger (`/api/harness/generate`)
- Artifact reads (`/api/harness/artifacts/{name}`)
- Rule-gated task run logging (`/api/tasks/run`)
- Deterministic component validation pipeline (`/api/validations/run`)
- One-shot autonomy cycle (`/api/autonomy/tick`)
- Simple system summary (`/api/harness/status`)
- GitHub webhook ingestion (`/api/integrations/github/webhook`)
- Deterministic task queue + claim-next (`/api/tasks/queue`, `/api/tasks/claim-next`)
- Deterministic executor run-once (`/api/executor/run-once`)
- Deterministic executor loop runner (`/api/executor/run-loop`)

All AI features (task hint generation and violation explanations) are routed through the OpenAI Responses API using `OPENAI_API_KEY`.

## Local dev auth behavior

For fast end-to-end verification, non-auth control-plane endpoints allow missing bearer tokens when:

```bash
DEV_NO_AUTH=true
```

This is intended for local development only. Keep `DEV_NO_AUTH=false` in shared/staging/prod environments.

## Deterministic success criteria pipeline

Harness-native component criteria live in:

- `harness/validations/components.yaml`

Run manually:

```bash
.venv/bin/python scripts/run_validation_pipeline.py
```

CLI equivalent:

```bash
.venv/bin/python scripts/hh.py validate --local
```

Result is written to:

- `harness/state/ValidationReport.json`

## Deterministic task queue

Build queue from TaskDAG + task runs:

```bash
.venv/bin/python scripts/build_task_queue.py
```

API-backed CLI queue summary:

```bash
.venv/bin/python scripts/hh.py queue --backend-url http://localhost:8000
```

Result is written to:

- `harness/state/TaskQueue.json`
- `harness/state/ExecutorReport.json` (after executor run)
- `harness/state/ExecutorLoopReport.json` (after executor loop run)

## Autonomous tick (generate + validate + OpenAI planning)

Run one autonomous cycle:

```bash
.venv/bin/python scripts/run_autonomy_tick.py \
  --commit-sha auto-1 \
  --changed-files "services/auth/login.py,services/task-dag/engine.py"
```

Output:

- `harness/state/AutonomyReport.json` with prioritized next actions.

API equivalent:

- `POST /api/autonomy/tick`

Autonomy tick behavior now includes deterministic DAG-order auto-claim:

- if no task is running, the first `Ready` task in DAG order is auto-claimed
- response includes `auto_claimed_task_id`
- if no `Ready` harness task exists, response includes:
  - `blocked_reason: blocked_no_harness_task`
  - `user_action_required` prompting harness task definition updates

## GitHub webhook mode (hands-off operation)

Set in `.env`:

```bash
GITHUB_WEBHOOK_SECRET=your_shared_secret
```

Configure GitHub push webhook to:

- `POST /api/integrations/github/webhook`

On each push event, HarnessHub will:

1. map changed files from commit payload
2. run generator + deterministic validations
3. ask OpenAI for prioritized next actions
4. write `harness/state/AutonomyReport.json`

Quick health summary:

- `GET /api/harness/status`
