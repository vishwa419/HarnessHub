from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends

from ..dependencies import current_actor
from ..schemas import ExecutorLoopRequest, ExecutorLoopResponse, ExecutorRunRequest, ExecutorRunResponse
from ..services.execution_service import executor_run_loop, executor_run_once_impl

router = APIRouter()


@router.post("/api/projects/{project_id}/executor/run-once", response_model=ExecutorRunResponse)
def executor_run_once(project_id: str, req: ExecutorRunRequest, user: Dict[str, Any] = Depends(current_actor)) -> ExecutorRunResponse:
    return executor_run_once_impl(req, user, project_id=project_id)


@router.post("/api/projects/{project_id}/executor/run-loop", response_model=ExecutorLoopResponse)
def executor_run_loop_endpoint(
    project_id: str,
    req: ExecutorLoopRequest,
    user: Dict[str, Any] = Depends(current_actor),
) -> ExecutorLoopResponse:
    return executor_run_loop(req, user, project_id=project_id)

