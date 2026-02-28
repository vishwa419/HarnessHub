from __future__ import annotations

from typing import Any, Dict, List

from ..db import insert_project_artifact
from ..harness_runtime import (
    append_flow_event,
    archive_run_snapshot,
    read_json_artifact,
    run_generator,
    run_state_projection_pipeline,
    run_task_queue_pipeline,
    run_validation_pipeline,
    write_build_activity_report,
    write_execution_manifest,
)


def _persist_latest_artifacts(project_id: str, run_id: str) -> None:
    artifact_names = [
        "system_graph",
        "impact_map",
        "task_dag",
        "system_state",
        "validation_report",
        "task_queue",
        "autonomy_report",
        "build_activity_report",
        "executor_report",
        "executor_loop_report",
        "execution_manifest",
    ]
    for name in artifact_names:
        try:
            payload = read_json_artifact(name)
        except Exception:
            continue
        try:
            insert_project_artifact(project_id=project_id, run_id=run_id, artifact_type=name, payload=payload)
        except Exception:
            continue


def run_manual_generate(commit_sha: str, changed_files: List[str], actor: str, project_id: str | None = None) -> Dict[str, Any]:
    manifest = write_execution_manifest(
        commit_sha=commit_sha,
        changed_files=changed_files,
        trigger="manual_generate",
        actor=actor,
        project_id=project_id,
    )
    append_flow_event(
        {
            "type": "manual_generate_started",
            "refs": {"commitSha": commit_sha, "runId": manifest["runId"]},
            "meta": {"changed_files_count": len(changed_files)},
            "projectId": project_id,
        }
    )
    out = run_generator(commit_sha, changed_files)
    write_build_activity_report(
        {
            "currentTaskId": "task.manual_generate",
            "currentModuleId": "module.specCompiler",
            "status": "executing",
            "message": "Generating deterministic harness artifacts.",
            "runId": manifest["runId"],
        }
    )
    validation = run_validation_pipeline()
    queue = run_task_queue_pipeline()
    state = run_state_projection_pipeline()
    snapshot = archive_run_snapshot(manifest["runId"])
    if project_id:
        _persist_latest_artifacts(project_id, manifest["runId"])
    append_flow_event(
        {
            "type": "manual_generate_completed",
            "refs": {"commitSha": commit_sha, "runId": manifest["runId"]},
            "meta": {"overall_passed": bool(validation.get("overallPassed")), "snapshot_path": snapshot},
            "projectId": project_id,
        }
    )
    return {
        "ok": True,
        "output": out,
        "validation": validation,
        "queue": queue,
        "state": state,
        "run_id": manifest["runId"],
        "snapshot_path": snapshot,
    }

