from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException

from ..db import get_latest_project_artifact, list_recent_project_flow_events, list_recent_project_task_runs
from ..dependencies import current_actor
from ..schemas import ArtifactResponse, GenerateRequest, HarnessStatusResponse
from ..services import run_manual_generate

router = APIRouter()


@router.post("/api/projects/{project_id}/generate")
def generate(project_id: str, req: GenerateRequest, _: Dict[str, Any] = Depends(current_actor)) -> Dict[str, Any]:
    try:
        result = run_manual_generate(req.commit_sha, req.changed_files, actor="user", project_id=project_id)
    except Exception as err:
        raise HTTPException(status_code=500, detail=f"Generator failed: {err}") from err
    return result


@router.get("/api/projects/{project_id}/artifacts/{name}", response_model=ArtifactResponse)
def artifact(project_id: str, name: str, _: Dict[str, Any] = Depends(current_actor)) -> ArtifactResponse:
    if name == "task_runs":
        return ArtifactResponse(name=name, data=list_recent_project_task_runs(project_id))
    if name == "flow_telemetry":
        return ArtifactResponse(name=name, data=list_recent_project_flow_events(project_id))
    row = get_latest_project_artifact(project_id, name)
    if not row:
        raise HTTPException(status_code=404, detail=f"Artifact not found for project: {name}")
    return ArtifactResponse(name=name, data=row.get("payload") or {})


@router.get("/api/projects/{project_id}/status", response_model=HarnessStatusResponse)
def harness_status(project_id: str, _: Dict[str, Any] = Depends(current_actor)) -> HarnessStatusResponse:
    try:
        system_graph = (get_latest_project_artifact(project_id, "system_graph") or {}).get("payload") or {}
        task_dag = (get_latest_project_artifact(project_id, "task_dag") or {}).get("payload") or {}
        validation = (get_latest_project_artifact(project_id, "validation_report") or {}).get("payload") or {}
        autonomy = (get_latest_project_artifact(project_id, "autonomy_report") or {}).get("payload") or {}
        queue = (get_latest_project_artifact(project_id, "task_queue") or {}).get("payload") or {}
    except Exception as err:
        raise HTTPException(status_code=500, detail=f"Failed to read status artifacts: {err}") from err
    return HarnessStatusResponse(
        overall_passed=bool(validation.get("overallPassed")),
        module_count=len(system_graph.get("nodes", [])),
        task_count=len(task_dag.get("nodes", [])) if task_dag.get("nodes") else int(queue.get("summary", {}).get("ready", 0)),
        open_actions=len(autonomy.get("actions", [])),
    )

