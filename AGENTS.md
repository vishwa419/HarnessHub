# HarnessHub Agent Map

Start from this file, then load harness policy files in this order:

1. `harness/system.yaml`
2. `harness/rules.global.yaml`
3. `harness/modules/<target-module>/module.yaml`

## Operating Rules

- Treat harness files as the source of truth for scope, dependencies, and constraints.
- Do not propose or implement module edges that are not declared in `harness/system.yaml`.
- For task execution, only modify files within resolved module/task scope.
- If any requirement conflicts with harness rules, prefer harness rules and report the conflict.
- Harness rules always take precedence over any Cursor/local assistant rule.
- Generated artifacts under `harness/generated/` and `harness/state/` must be produced by scripts, not manually edited.
- Hard-stop on drift: if a requested change is not represented by harness-defined module/workflow/rule/task intent, update harness first and do not implement product code.
- Hard-stop on feature creep: do not add UI controls/endpoints/automation steps unless they are explicitly required by harness workflow + validation criteria.
- If DAG has no harness-defined executable tasks, report `blocked_no_harness_task`, ask the user to add a harness task, then continue only after task intent is added in harness.
- Every execution must include `harnessId` in output artifacts and verify governance bootstrap files before proceeding.
- Auto-claim behavior must choose the first `Ready` task by deterministic DAG order only.
- Every execution must update `harness/state/BuildActivityReport.json` with current task/module/status.
- In user-facing updates, always state what is currently being built and which task ID it maps to.
- Harness commit-loop is mandatory for `harness/**/*.yaml` and `README.md`; false verdict blocks apply by default.
- Harness source changes must auto-trigger artifact generation and DAG-based task execution; do not require manual execution controls.

## Artifact Generation

Use:

`python scripts/generate_harness_artifacts.py --repo-root .`
