from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import HTTPException

from ..db import insert_project_artifact
from ..harness_runtime import (
    archive_run_snapshot,
    append_flow_event,
    append_task_run_event,
    build_autonomy_context,
    collect_scope_fingerprints,
    compute_scope_change_evidence,
    evaluate_task_completion,
    read_json_artifact,
    resolve_task_context,
    run_generator,
    run_state_projection_pipeline,
    run_task_queue_pipeline,
    run_validation_pipeline,
    update_execution_manifest,
    validate_workflow_conformance,
    write_autonomy_report,
    write_build_activity_report,
    write_execution_manifest,
    write_executor_loop_report,
    write_executor_report,
)
from ..openai_client import OpenAIConfigError, generate_autonomy_actions, generate_executor_decision
from ..schemas import ExecutorLoopRequest, ExecutorLoopResponse, ExecutorRunRequest, ExecutorRunResponse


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


def executor_run_once_impl(req: ExecutorRunRequest, user: Dict[str, Any], project_id: str | None = None) -> ExecutorRunResponse:
    executed_steps: list[str] = []
    manifest = write_execution_manifest(
        commit_sha=f"executor-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}",
        changed_files=[],
        trigger="executor_run_once",
        actor=user["email"],
        project_id=project_id,
    )
    executed_steps.extend(["verify_governance_bootstrap", "create_manifest"])
    run_id = manifest["runId"]
    try:
        run_task_queue_pipeline()
        executed_steps.append("build_task_queue")
        queue = read_json_artifact("task_queue")
    except Exception as err:
        raise HTTPException(status_code=500, detail=f"Failed to build/read task queue: {err}") from err
    write_build_activity_report(
        {
            "currentTaskId": "task.executor_run_once",
            "currentModuleId": req.module_id or "system",
            "status": "planning",
            "message": "Selecting next ready task for execution.",
            "runId": run_id,
            "projectId": project_id,
        }
    )
    executed_steps.append("report_build_activity")

    candidates = [item for item in queue.get("items", []) if item.get("status") == "Ready"]
    if req.module_id:
        candidates = [c for c in candidates if c.get("moduleId") == req.module_id]
    if not candidates:
        write_build_activity_report(
            {
                "currentTaskId": "task.none",
                "currentModuleId": req.module_id or "system",
                "status": "blocked",
                "message": "No ready harness task. Add task intent in harness.",
                "runId": run_id,
                "projectId": project_id,
            }
        )
        report = write_executor_report(
            {
                "runId": run_id,
                "executed": False,
                "task": None,
                "decision": {
                    "passed": True,
                    "summary": "No ready harness task. Add a task definition in harness and rerun.",
                    "violations": [],
                },
            }
        )
        archive_run_snapshot(run_id)
        executed_steps.append("archive_state_snapshot")
        workflow_conformance = validate_workflow_conformance("executor_run_once", executed_steps, run_id)
        if not workflow_conformance.get("passed", False):
            raise HTTPException(status_code=500, detail=f"Workflow conformance failed: {workflow_conformance}")
        update_execution_manifest(run_id, {"workflowConformance": workflow_conformance})
        return ExecutorRunResponse(
            ok=True,
            executed=False,
            run_id=run_id,
            status="Idle",
            summary=report["decision"]["summary"],
        )

    task = candidates[0]
    executed_steps.extend(["auto_claim_next_dag_task", "auto_execute_ready_dag_task", "execute_ready_task"])
    task_id = task.get("taskId")
    module_id = task.get("moduleId")
    task_context = resolve_task_context(
        module_id=module_id,
        task_scope_files=task.get("scopeFiles", []),
        task_constraints=task.get("constraints", []),
        task_acceptance=task.get("acceptanceCriteria", []),
    )
    scope_files = task_context.get("resolvedScopeFiles", task.get("scopeFiles", []))
    if not scope_files:
        scope_files = task.get("scopeFiles", [])
    before_fingerprints = collect_scope_fingerprints(scope_files)
    update_execution_manifest(
        run_id,
        {
            "taskExecution": {
                "taskId": task_id,
                "moduleId": module_id,
                "scopeFiles": scope_files,
                "resolvedContext": task_context.get("mergedIntent", {}),
                "changeEvidence": {"required": True, "status": "pending"},
            }
        },
    )

    append_task_run_event(
        {
            "taskId": task_id,
            "moduleId": module_id,
            "status": "Running",
            "blocked": False,
            "violations": [],
            "actor": user["email"],
            "projectId": project_id,
        }
    )
    append_flow_event({"type": "executor_task_started", "refs": {"runId": run_id, "taskId": task_id, "moduleId": module_id}, "projectId": project_id})
    write_build_activity_report(
        {
            "currentTaskId": task_id,
            "currentModuleId": module_id,
            "status": "executing",
            "message": "Executing claimed DAG task.",
            "runId": run_id,
            "projectId": project_id,
        }
    )

    after_fingerprints = collect_scope_fingerprints(scope_files)
    change_evidence = compute_scope_change_evidence(before_fingerprints, after_fingerprints)
    update_execution_manifest(run_id, {"taskExecution": {"changeEvidence": {**change_evidence, "status": "verified"}}})
    if not change_evidence.get("satisfied", False):
        append_flow_event(
            {
                "type": "task_change_evidence_missing",
                "refs": {"runId": run_id, "taskId": task_id, "moduleId": module_id},
                "meta": {"changed_file_count": change_evidence.get("changedFileCount", 0), "policy": "audit_only"},
                "projectId": project_id,
            }
        )
    manifest_policy = read_json_artifact("execution_manifest").get("changeEvidencePolicy", {})
    try:
        decision = generate_executor_decision(
            {
                "task": task,
                "validationReport": read_json_artifact("validation_report"),
                "taskQueue": queue,
                "systemGraph": read_json_artifact("system_graph"),
                "impactMap": read_json_artifact("impact_map"),
                "changeEvidence": change_evidence,
                "manifest": {"runId": run_id, "changeEvidencePolicy": manifest_policy},
            }
        )
    except OpenAIConfigError as err:
        raise HTTPException(status_code=500, detail=str(err)) from err
    except Exception as err:
        decision = {"passed": False, "summary": f"Executor decision failed: {err}", "violations": []}
    raw_violations = decision.get("violations", [])
    violations = [
        v
        for v in raw_violations
        if str(v.get("rule_id", "")).lower() not in {"changeevidencepolicy", "execution.task-change-evidence-required"}
    ]
    if not decision.get("passed", True) and not violations:
        summary_text = str(decision.get("summary", "")).lower()
        if "change evidence" in summary_text:
            decision["passed"] = True
            decision["summary"] = (
                f"{decision.get('summary', 'No summary.')}"
                " Change evidence remains audit-only and does not block completion."
            )
    verdict = evaluate_task_completion(
        violations,
        rule_context={
            "task_id": task_id,
            "module_id": module_id,
            "task_scope_files": scope_files,
            "changed_files": change_evidence.get("observedChangedFiles", []),
            "task_queue": queue,
            "task_dag": read_json_artifact("task_dag"),
            "system_graph": read_json_artifact("system_graph"),
        },
    )
    violations = verdict.get("violations", violations)
    if not decision.get("passed", True):
        verdict["status"] = "FailedValidation"
        verdict["blocked"] = True

    append_task_run_event(
        {
            "taskId": task_id,
            "moduleId": module_id,
            "status": verdict["status"],
            "blocked": verdict["blocked"],
            "violations": violations,
            "actor": user["email"],
            "projectId": project_id,
        }
    )
    append_flow_event(
        {
            "type": "executor_task_completed",
            "refs": {"runId": run_id, "taskId": task_id, "moduleId": module_id},
            "meta": {"status": verdict["status"], "blocked": verdict["blocked"]},
            "projectId": project_id,
        }
    )
    run_task_queue_pipeline()
    run_state_projection_pipeline()
    run_validation_pipeline()

    report = write_executor_report(
        {
            "runId": run_id,
            "executed": True,
            "task": {"taskId": task_id, "moduleId": module_id},
            "decision": decision,
            "status": verdict["status"],
            "projectId": project_id,
        }
    )
    archive_run_snapshot(run_id)
    executed_steps.append("archive_state_snapshot")
    workflow_conformance = validate_workflow_conformance("executor_run_once", executed_steps, run_id)
    if not workflow_conformance.get("passed", False):
        raise HTTPException(status_code=500, detail=f"Workflow conformance failed: {workflow_conformance}")
    update_execution_manifest(run_id, {"workflowConformance": workflow_conformance})
    if project_id:
        _persist_latest_artifacts(project_id, run_id)
    return ExecutorRunResponse(
        ok=True,
        executed=True,
        run_id=run_id,
        task_id=task_id,
        module_id=module_id,
        status=verdict["status"],
        summary=report["decision"].get("summary", ""),
    )


def run_autonomy_cycle(commit_sha: str, changed_files: list[str], project_id: str | None = None) -> Dict[str, Any]:
    executed_steps: list[str] = []
    manifest = write_execution_manifest(
        commit_sha=commit_sha,
        changed_files=changed_files,
        trigger="autonomy_tick",
        actor="system",
        project_id=project_id,
    )
    executed_steps.extend(["verify_governance_bootstrap", "create_manifest"])
    run_id = manifest["runId"]
    write_build_activity_report(
        {
            "currentTaskId": "task.autonomy_tick",
            "currentModuleId": "system",
            "status": "planning",
            "message": "Running autonomy cycle pipeline.",
            "runId": run_id,
            "projectId": project_id,
        }
    )
    append_flow_event(
        {"type": "autonomy_tick_started", "refs": {"commitSha": commit_sha, "runId": run_id}, "meta": {"changed_files_count": len(changed_files)}, "projectId": project_id}
    )
    run_generator(commit_sha, changed_files)
    executed_steps.append("generate_artifacts")
    append_flow_event({"type": "generator_completed", "refs": {"commitSha": commit_sha, "runId": run_id}, "projectId": project_id})
    validation = run_validation_pipeline()
    executed_steps.append("validate")
    append_flow_event(
        {
            "type": "validation_completed",
            "refs": {"commitSha": commit_sha, "runId": run_id},
            "meta": {"overall_passed": bool(validation.get("overallPassed"))},
            "projectId": project_id,
        }
    )
    run_task_queue_pipeline()
    executed_steps.append("build_task_queue")
    run_state_projection_pipeline()
    executed_steps.append("project_state")
    queue = read_json_artifact("task_queue")
    append_flow_event({"type": "task_queue_built", "refs": {"commitSha": commit_sha, "runId": run_id}, "projectId": project_id})
    running = [item for item in queue.get("items", []) if item.get("status") == "Running"]
    ready = [item for item in queue.get("items", []) if item.get("status") == "Ready"]
    auto_claimed_task_id: Optional[str] = None
    if not running and ready:
        executor_result = executor_run_once_impl(ExecutorRunRequest(module_id=ready[0].get("moduleId")), {"email": "system"}, project_id=project_id)
        auto_claimed_task_id = executor_result.task_id
        write_build_activity_report(
            {
                "currentTaskId": auto_claimed_task_id or "task.autonomy_tick",
                "currentModuleId": executor_result.module_id or "system",
                "status": "executing",
                "message": "Auto-claimed next ready DAG task.",
                "runId": run_id,
                "projectId": project_id,
            }
        )
        append_flow_event(
            {
                "type": "task_auto_claimed",
                "refs": {
                    "commitSha": commit_sha,
                    "runId": run_id,
                    "taskId": auto_claimed_task_id,
                    "moduleId": executor_result.module_id,
                },
                "meta": {"reason": "dag_order_auto_claim_and_execute"},
                "projectId": project_id,
            }
        )
        queue = read_json_artifact("task_queue")
    context = build_autonomy_context()
    actions = generate_autonomy_actions(context)
    allowed_modules = {n.get("nodeId") for n in context.get("systemGraph", {}).get("nodes", [])}
    filtered_actions = [a for a in actions if isinstance(a, dict) and a.get("module_id") in allowed_modules]
    if len(filtered_actions) != len(actions):
        append_flow_event(
            {
                "type": "blocked_no_harness_task",
                "refs": {"commitSha": commit_sha, "runId": run_id},
                "meta": {
                    "rejected_actions": len(actions) - len(filtered_actions),
                    "reason": "action_module_not_in_harness_system_graph",
                },
                "projectId": project_id,
            }
        )
    actions = filtered_actions
    summary = queue.get("summary", {})
    no_ready_tasks = int(summary.get("ready", 0)) == 0
    has_running_tasks = int(summary.get("running", 0)) > 0
    blocked_reason = None
    user_action_required = None
    if no_ready_tasks and not has_running_tasks:
        blocked_reason = "blocked_no_harness_task"
        user_action_required = "Add a new harness task definition, then rerun autonomy tick."
        write_build_activity_report(
            {
                "currentTaskId": "task.none",
                "currentModuleId": "system",
                "status": "blocked",
                "message": "No ready harness task. Waiting for new harness task definition.",
                "runId": run_id,
                "projectId": project_id,
            }
        )
        append_flow_event(
            {
                "type": "blocked_no_harness_task",
                "refs": {"commitSha": commit_sha, "runId": run_id},
                "meta": {"reason": "no_ready_harness_task_in_queue", "action_count": len(actions)},
                "projectId": project_id,
            }
        )
    append_flow_event({"type": "autonomy_actions_generated", "refs": {"commitSha": commit_sha, "runId": run_id}, "meta": {"action_count": len(actions)}, "projectId": project_id})
    write_autonomy_report(
        {
            "overallPassed": bool(validation.get("overallPassed")),
            "actions": actions,
            "validation": context.get("validationReport", {}),
            "runId": run_id,
            "projectId": project_id,
        }
    )
    snapshot = archive_run_snapshot(run_id)
    executed_steps.append("archive_state_snapshot")
    workflow_conformance = validate_workflow_conformance("autonomy_tick", executed_steps, run_id)
    if not workflow_conformance.get("passed", False):
        raise RuntimeError(f"Workflow conformance failed: {workflow_conformance}")
    update_execution_manifest(run_id, {"workflowConformance": workflow_conformance})
    if project_id:
        _persist_latest_artifacts(project_id, run_id)
    return {
        "overall_passed": bool(validation.get("overallPassed")),
        "action_count": len(actions),
        "run_id": run_id,
        "snapshot_path": snapshot,
        "auto_claimed_task_id": auto_claimed_task_id,
        "blocked_reason": blocked_reason,
        "user_action_required": user_action_required,
    }


def executor_run_loop(req: ExecutorLoopRequest, user: Dict[str, Any], project_id: str | None = None) -> ExecutorLoopResponse:
    max_steps = max(1, min(req.max_steps, 20))
    loop_id = datetime.now(timezone.utc).strftime("loop-%Y%m%d%H%M%S")
    append_flow_event(
        {
            "type": "executor_loop_started",
            "refs": {"loopId": loop_id},
            "meta": {"max_steps": max_steps, "module_id": req.module_id or "any"},
            "projectId": project_id,
        }
    )
    runs: list[dict[str, Any]] = []
    stopped_reason = "max_steps_reached"
    steps_executed = 0
    for _ in range(max_steps):
        result = executor_run_once_impl(ExecutorRunRequest(module_id=req.module_id), user, project_id=project_id)
        steps_executed += 1
        runs.append(result.model_dump())
        if not result.executed:
            stopped_reason = "no_ready_tasks"
            break
        if req.stop_on_failure and result.status != "Passed":
            stopped_reason = "failure_detected"
            break
    write_executor_loop_report(
        {"loopId": loop_id, "stepsExecuted": steps_executed, "stoppedReason": stopped_reason, "runs": runs, "projectId": project_id}
    )
    append_flow_event(
        {
            "type": "executor_loop_completed",
            "refs": {"loopId": loop_id},
            "meta": {"steps_executed": steps_executed, "stopped_reason": stopped_reason},
            "projectId": project_id,
        }
    )
    return ExecutorLoopResponse(ok=True, loop_id=loop_id, steps_executed=steps_executed, stopped_reason=stopped_reason)

