#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.app.harness_runtime import (
    archive_run_snapshot,
    build_autonomy_context,
    run_generator,
    run_task_queue_pipeline,
    run_validation_pipeline,
    write_execution_manifest,
    write_autonomy_report,
)
from backend.app.openai_client import generate_autonomy_actions


def main() -> int:
    parser = argparse.ArgumentParser(description="Run autonomous HarnessHub tick")
    parser.add_argument("--commit-sha", default="auto-tick")
    parser.add_argument("--changed-files", default="")
    args = parser.parse_args()

    changed = [x.strip() for x in args.changed_files.split(",") if x.strip()]
    manifest = write_execution_manifest(
        commit_sha=args.commit_sha,
        changed_files=changed,
        trigger="cli_autonomy_tick",
        actor="cli",
    )
    run_generator(args.commit_sha, changed)
    validation = run_validation_pipeline()
    run_task_queue_pipeline()
    context = build_autonomy_context()
    actions = generate_autonomy_actions(context)
    report = write_autonomy_report(
        {
            "overallPassed": bool(validation.get("overallPassed")),
            "actions": actions,
            "validation": context.get("validationReport", {}),
            "runId": manifest["runId"],
        }
    )
    snapshot = archive_run_snapshot(manifest["runId"])
    print(
        json.dumps(
            {
                "overallPassed": report["overallPassed"],
                "actionCount": len(report.get("actions", [])),
                "runId": manifest["runId"],
                "snapshotPath": snapshot,
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
