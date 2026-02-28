from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException

from ..db import insert_project_artifact
from ..dependencies import current_actor
from ..harness_runtime import (
    append_flow_event,
    append_task_run_event,
    evaluate_task_completion,
    read_json_artifact,
    run_state_projection_pipeline,
    run_task_queue_pipeline,
    run_validation_pipeline,
)
from ..openai_client import OpenAIConfigError, generate_violation_explanation
from ..schemas import (
    AutonomyTickRequest,
    AutonomyTickResponse,
    ClaimNextTaskRequest,
    CompleteTaskRequest,
    TaskQueueResponse,
    TaskRunRequest,
    TaskRunResponse,
    ValidationPipelineResponse,
)
from ..services.execution_service import run_autonomy_cycle

router = APIRouter()


def _build_task_queue(project_id: str | None = None) -> Dict[str, Any]:
    try:
        run_task_queue_pipeline()
        queue = read_json_artifact("task_queue")
        if project_id:
            try:
                insert_project_artifact(project_id=project_id, run_id=None, artifact_type="task_queue", payload=queue)
            except Exception:
                pass
        return queue
    except Exception as err:
        raise HTTPException(status_code=500, detail=f"Failed to build/read task queue: {err}") from err


def _resolve_task_verdict(task_id: str, module_id: str, violations: list[Dict[str, Any]], passed: bool = True) -> Dict[str, Any]:
    verdict = evaluate_task_completion(violations, rule_context={"task_id": task_id, "module_id": module_id})
    merged_violations = verdict.get("violations", violations)
    if not passed:
        verdict["status"] = "FailedValidation"
        verdict["blocked"] = True
    return {"verdict": verdict, "violations": merged_violations}


def _generate_ai_explanation(task_id: str, module_id: str, status: str, violations: list[Dict[str, Any]]) -> str:
    try:
        return generate_violation_explanation({"taskId": task_id, "moduleId": module_id, "status": status, "violations": violations})
    except OpenAIConfigError as err:
        raise HTTPException(status_code=500, detail=str(err)) from err
    except Exception:
        return "AI explanation unavailable for this run."


def _record_task_run(
    task_id: str,
    module_id: str,
    verdict: Dict[str, Any],
    violations: list[Dict[str, Any]],
    actor_email: str,
    project_id: str | None = None,
) -> Dict[str, Any]:
    return append_task_run_event(
        {
            "taskId": task_id,
            "moduleId": module_id,
            "status": verdict["status"],
            "blocked": verdict["blocked"],
            "violations": violations,
            "actor": actor_email,
            "projectId": project_id,
        }
    )


@router.post("/api/projects/{project_id}/tasks/run", response_model=TaskRunResponse)
def run_task(project_id: str, req: TaskRunRequest, user: Dict[str, Any] = Depends(current_actor)) -> TaskRunResponse:
    payload_violations = [v.model_dump() for v in req.violations]
    resolved = _resolve_task_verdict(req.task_id, req.module_id, payload_violations)
    verdict = resolved["verdict"]
    merged_violations = resolved["violations"]
    event = _record_task_run(req.task_id, req.module_id, verdict, merged_violations, user["email"], project_id=project_id)
    append_flow_event(
        {
            "type": "task_run_recorded",
            "refs": {"taskId": req.task_id, "moduleId": req.module_id, "runId": event.get("runId")},
            "meta": {"status": verdict["status"], "blocked": verdict["blocked"]},
            "projectId": project_id,
        }
    )
    ai_explanation = _generate_ai_explanation(req.task_id, req.module_id, verdict["status"], merged_violations)
    return TaskRunResponse(
        run_id=event["runId"],
        status=verdict["status"],
        blocked=verdict["blocked"],
        violation_count=len(merged_violations),
        ai_explanation=ai_explanation,
    )


@router.post("/api/projects/{project_id}/validations/run", response_model=ValidationPipelineResponse)
def run_validations(project_id: str, _: Dict[str, Any] = Depends(current_actor)) -> ValidationPipelineResponse:
    try:
        result = run_validation_pipeline()
        try:
            insert_project_artifact(project_id=project_id, run_id=None, artifact_type="validation_report", payload=read_json_artifact("validation_report"))
        except Exception:
            pass
    except Exception as err:
        raise HTTPException(status_code=500, detail=f"Validation pipeline failed: {err}") from err
    return ValidationPipelineResponse(overall_passed=bool(result.get("overallPassed")), components=int(result.get("components", 0)))


@router.post("/api/projects/{project_id}/autonomy/tick", response_model=AutonomyTickResponse)
def autonomy_tick(project_id: str, req: AutonomyTickRequest, _: Dict[str, Any] = Depends(current_actor)) -> AutonomyTickResponse:
    try:
        result = run_autonomy_cycle(req.commit_sha, req.changed_files, project_id=project_id)
    except OpenAIConfigError as err:
        raise HTTPException(status_code=500, detail=str(err)) from err
    except Exception as err:
        raise HTTPException(status_code=500, detail=f"Autonomy tick failed: {err}") from err
    return AutonomyTickResponse(
        ok=True,
        overall_passed=result["overall_passed"],
        action_count=result["action_count"],
        run_id=result["run_id"],
        snapshot_path=result["snapshot_path"],
        auto_claimed_task_id=result.get("auto_claimed_task_id"),
        blocked_reason=result.get("blocked_reason"),
        user_action_required=result.get("user_action_required"),
    )


@router.get("/api/projects/{project_id}/task-queue", response_model=TaskQueueResponse)
def task_queue(project_id: str, _: Dict[str, Any] = Depends(current_actor)) -> TaskQueueResponse:
    queue = _build_task_queue(project_id)
    summary = queue.get("summary", {})
    return TaskQueueResponse(
        ready=int(summary.get("ready", 0)),
        blocked=int(summary.get("blocked", 0)),
        running=int(summary.get("running", 0)),
        done=int(summary.get("done", 0)),
        failed=int(summary.get("failed", 0)),
        next_task_ids=list(queue.get("nextTaskIds", [])),
    )


@router.post("/api/projects/{project_id}/tasks/claim-next")
def claim_next_task(project_id: str, req: ClaimNextTaskRequest, user: Dict[str, Any] = Depends(current_actor)) -> Dict[str, Any]:
    queue = _build_task_queue(project_id)

    candidates = [item for item in queue.get("items", []) if item.get("status") == "Ready"]
    if req.module_id:
        candidates = [c for c in candidates if c.get("moduleId") == req.module_id]
    if not candidates:
        append_flow_event(
            {
                "type": "blocked_no_harness_task",
                "refs": {"moduleId": req.module_id or "any"},
                "meta": {"reason": "claim_next_no_ready_task"},
                "projectId": project_id,
            }
        )
        return {
            "ok": True,
            "claimed": None,
            "blocked_reason": "blocked_no_harness_task",
            "user_action_required": "Add a harness task definition and regenerate artifacts.",
        }

    claimed = candidates[0]
    append_task_run_event(
        {
            "taskId": claimed.get("taskId"),
            "moduleId": claimed.get("moduleId"),
            "status": "Running",
            "blocked": False,
            "violations": [],
            "actor": user["email"],
            "projectId": project_id,
        }
    )
    append_flow_event(
        {
            "type": "task_claimed",
            "refs": {"taskId": claimed.get("taskId"), "moduleId": claimed.get("moduleId")},
            "meta": {"actor": user["email"]},
            "projectId": project_id,
        }
    )
    run_task_queue_pipeline()
    run_state_projection_pipeline()
    return {"ok": True, "claimed": claimed}


@router.post("/api/projects/{project_id}/tasks/complete", response_model=TaskRunResponse)
def complete_task(project_id: str, req: CompleteTaskRequest, user: Dict[str, Any] = Depends(current_actor)) -> TaskRunResponse:
    payload_violations = [v.model_dump() for v in req.violations]
    resolved = _resolve_task_verdict(req.task_id, req.module_id, payload_violations, passed=req.passed)
    verdict = resolved["verdict"]
    merged_violations = resolved["violations"]
    event = _record_task_run(req.task_id, req.module_id, verdict, merged_violations, user["email"], project_id=project_id)
    append_flow_event(
        {
            "type": "task_completed",
            "refs": {"taskId": req.task_id, "moduleId": req.module_id},
            "meta": {"status": verdict["status"], "blocked": verdict["blocked"]},
            "projectId": project_id,
        }
    )
    run_task_queue_pipeline()
    try:
        insert_project_artifact(project_id=project_id, run_id=None, artifact_type="task_queue", payload=read_json_artifact("task_queue"))
    except Exception:
        pass
    run_state_projection_pipeline()

    ai_explanation = _generate_ai_explanation(req.task_id, req.module_id, verdict["status"], merged_violations)
    return TaskRunResponse(
        run_id=event["runId"],
        status=verdict["status"],
        blocked=verdict["blocked"],
        violation_count=len(merged_violations),
        ai_explanation=ai_explanation,
    )

