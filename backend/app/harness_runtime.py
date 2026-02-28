from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List
from uuid import uuid4

from .harness_contract import list_editable_intent_paths, load_contract
from .db import (
    insert_project_artifact,
    insert_project_flow_event,
    insert_project_task_run,
    upsert_project_run,
)
from .harness_paths import ARTIFACT_MAP, REPO_ROOT
from .harness_runtime_context import (
    build_autonomy_context,
    collect_scope_fingerprints,
    compute_scope_change_evidence,
    resolve_task_context,
)
from .harness_runtime_policy import evaluate_task_completion
from .merge_utils import deep_merge

TRIGGER_WORKFLOW_STEPS = {
    "autonomy_tick": [
        "verify_governance_bootstrap",
        "create_manifest",
        "generate_artifacts",
        "validate",
        "build_task_queue",
        "project_state",
        "archive_state_snapshot",
    ],
    "executor_run_once": [
        "verify_governance_bootstrap",
        "create_manifest",
        "build_task_queue",
        "report_build_activity",
        "archive_state_snapshot",
    ],
}


def get_harness_id() -> str:
    system_cfg = load_contract(REPO_ROOT).get("system", {})
    return str(system_cfg.get("system", {}).get("id", "system.unknown"))


def assert_governance_bootstrap() -> None:
    contract = load_contract(REPO_ROOT)
    required_governance_files = [
        contract["paths"]["system"],
        contract["paths"]["rules"],
        REPO_ROOT / "AGENTS.md",
        REPO_ROOT / ".cursor/rules/harness-only-execution.mdc",
    ]
    missing = [str(path.relative_to(REPO_ROOT)) for path in required_governance_files if not path.exists()]
    if missing:
        raise RuntimeError(
            f"Harness governance bootstrap missing required files: {', '.join(missing)}. "
            "Restore harness governance files before execution."
        )


def _python_exec() -> str:
    venv_python = REPO_ROOT / ".venv/bin/python"
    if venv_python.exists():
        return str(venv_python)
    return sys.executable or "python3"


def run_generator(commit_sha: str, changed_files: List[str]) -> str:
    cmd = [
        _python_exec(),
        str(REPO_ROOT / "scripts/generate_harness_artifacts.py"),
        "--repo-root",
        str(REPO_ROOT),
        "--commit-sha",
        commit_sha,
    ]
    if changed_files:
        cmd.extend(["--changed-files", ",".join(changed_files)])
    return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout


def _run_json_script(script_name: str) -> Dict[str, Any]:
    cmd = [_python_exec(), str(REPO_ROOT / f"scripts/{script_name}")]
    result = subprocess.run(cmd, capture_output=True, text=True, check=True)
    try:
        return json.loads(result.stdout.strip() or "{}")
    except Exception:
        return {"raw": result.stdout.strip()}


def run_validation_pipeline() -> Dict[str, Any]:
    return _run_json_script("run_validation_pipeline.py")


def run_task_queue_pipeline() -> Dict[str, Any]:
    return _run_json_script("build_task_queue.py")


def run_state_projection_pipeline() -> Dict[str, Any]:
    return _run_json_script("project_system_state.py")


def read_json_artifact(name: str) -> Dict[str, Any]:
    if name not in ARTIFACT_MAP:
        raise ValueError(f"Unknown artifact: {name}")
    path = ARTIFACT_MAP[name]
    if not path.exists():
        raise FileNotFoundError(str(path))
    return json.loads(path.read_text(encoding="utf-8"))


def list_editable_intent_files() -> List[str]:
    return list_editable_intent_paths(REPO_ROOT)


def is_allowed_intent_path(path: str) -> bool:
    return path == "README.md" or path.startswith("harness/") and path.endswith(".yaml")


def read_repo_text(path: str) -> str:
    if not is_allowed_intent_path(path):
        raise ValueError(f"Path outside allowed intent scope: {path}")
    abs_path = (REPO_ROOT / path).resolve()
    return "" if not abs_path.exists() else abs_path.read_text(encoding="utf-8")


def _read_json_file(path: Path, default: Dict[str, Any]) -> Dict[str, Any]:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def read_intent_drafts() -> Dict[str, Any]:
    return _read_json_file(ARTIFACT_MAP["intent_drafts"], {"version": "1.0", "harnessId": get_harness_id(), "drafts": []})


def upsert_intent_draft(*, file_path: str, content: str, actor: str) -> Dict[str, Any]:
    if not is_allowed_intent_path(file_path):
        raise ValueError(f"Draft path outside allowed intent scope: {file_path}")
    drafts_doc = read_intent_drafts()
    drafts = drafts_doc.get("drafts", [])
    draft_id = hashlib.sha256(f"{file_path}:{content}".encode("utf-8")).hexdigest()[:12]
    item = {
        "draftId": draft_id,
        "filePath": file_path,
        "content": content,
        "actor": actor,
        "updatedAt": datetime.now(timezone.utc).isoformat(),
    }
    idx = next((i for i, d in enumerate(drafts) if d.get("draftId") == draft_id), None)
    drafts.append(item) if idx is None else drafts.__setitem__(idx, item)
    drafts_doc["drafts"] = drafts
    ARTIFACT_MAP["intent_drafts"].parent.mkdir(parents=True, exist_ok=True)
    ARTIFACT_MAP["intent_drafts"].write_text(json.dumps(drafts_doc, indent=2) + "\n", encoding="utf-8")
    return item


def get_intent_draft(draft_id: str) -> Dict[str, Any]:
    for item in read_intent_drafts().get("drafts", []):
        if item.get("draftId") == draft_id:
            return item
    raise FileNotFoundError(f"Draft not found: {draft_id}")


def write_commit_gate_report(payload: Dict[str, Any]) -> Dict[str, Any]:
    report = {"version": "1.0", "harnessId": get_harness_id(), "generatedAt": datetime.now(timezone.utc).isoformat(), **payload}
    path = ARTIFACT_MAP["commit_gate_report"]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def append_commit_errors(messages: List[str]) -> None:
    path = ARTIFACT_MAP["commit_errors_log"]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        for msg in messages:
            if msg.strip():
                f.write(msg.strip() + "\n")


def apply_intent_draft(draft: Dict[str, Any]) -> str:
    file_path = str(draft.get("filePath", ""))
    if not is_allowed_intent_path(file_path):
        raise ValueError(f"Draft path outside allowed intent scope: {file_path}")
    abs_path = (REPO_ROOT / file_path).resolve()
    abs_path.parent.mkdir(parents=True, exist_ok=True)
    abs_path.write_text(str(draft.get("content", "")), encoding="utf-8")
    return file_path


def load_rules_policy() -> Dict[str, Any]:
    return load_contract(REPO_ROOT).get("rules", {})


def append_task_run_event(payload: Dict[str, Any]) -> Dict[str, Any]:
    event = {"harnessId": get_harness_id(), "runId": str(uuid4()), "timestamp": datetime.now(timezone.utc).isoformat(), **payload}
    path = REPO_ROOT / "harness/state/TaskRuns.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event) + "\n")
    project_id = str(payload.get("projectId", "")).strip()
    if project_id:
        try:
            insert_project_task_run(project_id=project_id, run_id=event.get("runId"), payload=event)
        except Exception:
            pass
    return event


def append_flow_event(payload: Dict[str, Any]) -> Dict[str, Any]:
    event = {"harnessId": get_harness_id(), "timestamp": datetime.now(timezone.utc).isoformat(), **payload}
    path = REPO_ROOT / "harness/state/FlowTelemetry.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event) + "\n")
    project_id = str(payload.get("projectId", "")).strip()
    run_id = str((payload.get("refs") or {}).get("runId", "")).strip() or None
    if project_id:
        try:
            insert_project_flow_event(project_id=project_id, run_id=run_id, payload=event)
        except Exception:
            pass
    return event


def _write_named_report(name: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    report = {"version": "1.0", "harnessId": get_harness_id(), "generatedAt": datetime.now(timezone.utc).isoformat(), **payload}
    path = ARTIFACT_MAP[name]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    project_id = str(payload.get("projectId", "")).strip()
    run_id = str(payload.get("runId", "")).strip() or None
    if project_id:
        try:
            insert_project_artifact(project_id=project_id, run_id=run_id, artifact_type=name, payload=report)
        except Exception:
            pass
    return report


def write_autonomy_report(payload: Dict[str, Any]) -> Dict[str, Any]:
    return _write_named_report("autonomy_report", payload)


def write_build_activity_report(payload: Dict[str, Any]) -> Dict[str, Any]:
    return _write_named_report("build_activity_report", payload)


def write_executor_report(payload: Dict[str, Any]) -> Dict[str, Any]:
    return _write_named_report("executor_report", payload)


def write_executor_loop_report(payload: Dict[str, Any]) -> Dict[str, Any]:
    return _write_named_report("executor_loop_report", payload)


def _stable_hash(payload: Dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


def write_execution_manifest(*, commit_sha: str, changed_files: List[str], trigger: str, actor: str, project_id: str | None = None) -> Dict[str, Any]:
    assert_governance_bootstrap()
    run_seed = {
        "harnessId": get_harness_id(),
        "commitSha": commit_sha,
        "changedFiles": sorted(changed_files),
        "trigger": trigger,
        "actor": actor,
        "timeBucket": datetime.now(timezone.utc).strftime("%Y%m%d%H%M"),
    }
    run_id = _stable_hash(run_seed)[:16]
    manifest = {
        "version": "1.0",
        "harnessId": get_harness_id(),
        "runId": run_id,
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "trigger": trigger,
        "actor": actor,
        "commitSha": commit_sha,
        "changedFiles": sorted(changed_files),
        "snapshotPath": f"harness/state/runs/{run_id}",
        "governanceBootstrapVerified": True,
        "changeEvidencePolicy": {"taskScopedChangesRequired": True, "blocksTaskCompletion": False, "mode": "audit_only"},
    }
    path = ARTIFACT_MAP["execution_manifest"]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    if project_id:
        try:
            upsert_project_run(
                project_id=project_id,
                run_id=run_id,
                trigger=trigger,
                actor_email=actor,
                commit_sha=commit_sha,
                status="running",
                metadata={"changedFiles": sorted(changed_files)},
            )
            insert_project_artifact(project_id=project_id, run_id=run_id, artifact_type="execution_manifest", payload=manifest)
        except Exception:
            pass
    return manifest


def update_execution_manifest(run_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
    path = ARTIFACT_MAP["execution_manifest"]
    if not path.exists():
        raise FileNotFoundError(str(path))
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest.get("runId") != run_id:
        raise RuntimeError(f"Execution manifest runId mismatch: expected {run_id}, found {manifest.get('runId')}")
    merged = deep_merge(manifest, updates)
    path.write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")
    project_id = str(merged.get("projectId", "")).strip()
    if project_id:
        try:
            status = "completed" if merged.get("workflowConformance", {}).get("passed") else "running"
            upsert_project_run(
                project_id=project_id,
                run_id=run_id,
                trigger=str(merged.get("trigger", "unknown")),
                actor_email=str(merged.get("actor", "")) or None,
                commit_sha=str(merged.get("commitSha", "")) or None,
                status=status,
                snapshot_path=str(merged.get("snapshotPath", "")) or None,
                metadata={"workflowConformance": merged.get("workflowConformance", {})},
            )
            insert_project_artifact(project_id=project_id, run_id=run_id, artifact_type="execution_manifest", payload=merged)
        except Exception:
            pass
    return merged


def archive_run_snapshot(run_id: str) -> str:
    dest = REPO_ROOT / "harness/state/runs" / run_id
    dest.mkdir(parents=True, exist_ok=True)
    files = {
        "SystemGraph.json": ARTIFACT_MAP["system_graph"],
        "ImpactMap.json": ARTIFACT_MAP["impact_map"],
        "TaskDAG.json": ARTIFACT_MAP["task_dag"],
        "SystemState.json": ARTIFACT_MAP["system_state"],
        "ValidationReport.json": ARTIFACT_MAP["validation_report"],
        "TaskQueue.json": ARTIFACT_MAP["task_queue"],
        "AutonomyReport.json": ARTIFACT_MAP["autonomy_report"],
        "BuildActivityReport.json": ARTIFACT_MAP["build_activity_report"],
        "ExecutorReport.json": ARTIFACT_MAP["executor_report"],
        "ExecutorLoopReport.json": ARTIFACT_MAP["executor_loop_report"],
        "ExecutionManifest.json": ARTIFACT_MAP["execution_manifest"],
    }
    for out_name, src in files.items():
        if src.exists():
            shutil.copy2(src, dest / out_name)
    return str(dest)


def validate_workflow_conformance(trigger: str, executed_steps: List[str], run_id: str) -> Dict[str, Any]:
    workflow = load_contract(REPO_ROOT).get("workflow", {}).get("workflow", {})
    step_map = {s.get("id"): s for s in workflow.get("steps", []) if s.get("id")}
    expected_steps = TRIGGER_WORKFLOW_STEPS.get(trigger, [])
    missing_steps = [sid for sid in expected_steps if sid not in executed_steps]
    ordering_ok = True
    last_index = -1
    for sid in expected_steps:
        try:
            idx = executed_steps.index(sid)
        except ValueError:
            ordering_ok = False
            break
        if idx < last_index:
            ordering_ok = False
            break
        last_index = idx
    missing_outputs: List[str] = []
    for sid in expected_steps:
        output = str(step_map.get(sid, {}).get("output", "")).strip()
        if not output:
            continue
        rel = output.replace("<run_id>", run_id)
        if not (REPO_ROOT / rel).resolve().exists():
            missing_outputs.append(rel)
    passed = not missing_steps and ordering_ok and not missing_outputs
    return {
        "trigger": trigger,
        "expectedSteps": expected_steps,
        "executedSteps": executed_steps,
        "missingSteps": missing_steps,
        "orderingOk": ordering_ok,
        "missingOutputs": missing_outputs,
        "passed": passed,
    }

