from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Query

from ..db import get_latest_project_snapshot, upsert_project
from ..dependencies import current_actor
from ..project_store import persist_project_harness_snapshot
from ..schemas import (
    ProjectWizardProposalRequest,
    ProjectWizardProposalResponse,
    ProjectLatestSnapshotResponse,
    ProjectListResponse,
    ProjectRepoFileResponse,
    ProjectRepoTreeResponse,
    ProjectSnapshotsResponse,
)
from ..services import (
    get_project_snapshots,
    get_projects,
    list_project_tree,
    bootstrap_project_from_prompt,
    propose_project_from_wizard,
    read_project_file
)

router = APIRouter()
REPO_ROOT = Path(__file__).resolve().parents[3]


def _http_500(prefix: str, err: Exception) -> HTTPException:
    return HTTPException(status_code=500, detail=f"{prefix}: {err}")


def _get_latest_snapshot_or_404(project_id: str) -> Dict[str, Any]:
    snapshot = get_latest_project_snapshot(project_id=project_id)
    if not snapshot:
        raise HTTPException(status_code=404, detail="No snapshot found for selected project")
    return snapshot


def _project_key(name: str) -> str:
    key = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return key or "project"


@router.post("/api/projects")
def create_project(
    payload: Dict[str, Any],
    user: Dict[str, Any] = Depends(current_actor),
) -> Dict[str, Any]:
    name = str(payload.get("name", "")).strip()
    if not name:
        raise HTTPException(status_code=400, detail="Project name is required")
    try:
        project_id = upsert_project(project_key=_project_key(name), name=name, current_profile={})
    except Exception as err:
        raise _http_500("Project create failed", err) from err
    return {"ok": True, "project_id": project_id, "name": name, "created_by": user.get("email")}


@router.post("/api/projects/wizard/proposal", response_model=ProjectWizardProposalResponse)
def wizard_proposal(
    req: ProjectWizardProposalRequest,
    _: Dict[str, Any] = Depends(current_actor),
) -> ProjectWizardProposalResponse:
    try:
        proposal = propose_project_from_wizard(req.model_dump())
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    except Exception as err:
        raise _http_500("Project wizard proposal failed", err) from err
    return ProjectWizardProposalResponse(ok=True, name=req.name, **proposal)


@router.post("/api/projects/wizard/create")
def wizard_create(
    payload: Dict[str, Any],
    user: Dict[str, Any] = Depends(current_actor),
) -> Dict[str, Any]:
    name = str(payload.get("name", "")).strip()
    if not name:
        raise HTTPException(status_code=400, detail="Project name is required")
    tech_stack = str(payload.get("tech_stack", "")).strip()
    modules = payload.get("modules", [])
    description = str(payload.get("description", "")).strip()
    if not description:
        description = str((payload.get("proposal") or {}).get("rationale", "")).strip()
    if not description:
        description = f"{name} project generated from wizard preset {payload.get('preset', 'custom')}."
    backend = "node-express" if "node" in tech_stack.lower() or "express" in tech_stack.lower() else "python-fastapi"
    frontend = "react" if "react" in tech_stack.lower() else "javascript-vite"
    merged_description = (
        f"{description}\n\n"
        f"Tech stack: {tech_stack}\n"
        f"Project structure: {payload.get('project_structure', 'modular-monorepo')}\n"
        f"Modules: {', '.join(modules) if isinstance(modules, list) else str(modules)}\n"
        f"Rules: {payload.get('rules', '')}\n"
        f"Line limit: {payload.get('line_limit', 500)}\n"
        f"Function length limit: {payload.get('function_length_limit', 80)}\n"
        f"Lint rules: {payload.get('lint_rules', '')}\n"
        f"Module split rules: {payload.get('module_split_rules', '')}\n"
    )
    try:
        created = bootstrap_project_from_prompt(
            repo_root=REPO_ROOT,
            name=name,
            description=merged_description,
            backend=backend,
            frontend=frontend,
            package_manager_backend="pip",
            package_manager_frontend="npm",
        )
        stored = persist_project_harness_snapshot(
            repo_root=REPO_ROOT / str(created.get("repo_path", "")),
            project_name=name,
            project_key=created.get("project_key"),
            source="api.projects.wizard_create",
            actor_email=user.get("email"),
            metadata={"proposal": payload.get("proposal", {}), "preset": payload.get("preset", "custom")},
        )
        project_id = stored["project_id"]
        snapshot_id = stored["snapshot_id"]
    except Exception as err:
        raise _http_500("Project wizard create failed", err) from err
    return {
        "ok": True,
        "project_id": project_id,
        "snapshot_id": snapshot_id,
        "name": name,
        "repo_path": created.get("repo_path"),
        "generated_files": created.get("generated_files", []),
        "module_count": created.get("module_count", 0),
    }


@router.get("/api/projects", response_model=ProjectListResponse)
def project_list(
    limit: int = Query(30, ge=1, le=200),
    _: Dict[str, Any] = Depends(current_actor),
) -> ProjectListResponse:
    try:
        projects = get_projects(limit=limit)
    except Exception as err:
        raise _http_500("Project list failed", err) from err
    return ProjectListResponse(ok=True, projects=projects)


@router.get("/api/projects/{project_id}/snapshots", response_model=ProjectSnapshotsResponse)
def project_snapshots(
    project_id: str,
    limit: int = Query(20, ge=1, le=200),
    _: Dict[str, Any] = Depends(current_actor),
) -> ProjectSnapshotsResponse:
    try:
        snapshots = get_project_snapshots(project_id=project_id, limit=limit)
    except Exception as err:
        raise _http_500("Project snapshots failed", err) from err
    return ProjectSnapshotsResponse(ok=True, snapshots=snapshots)


@router.get("/api/projects/{project_id}/latest", response_model=ProjectLatestSnapshotResponse)
def project_latest_snapshot(
    project_id: str,
    _: Dict[str, Any] = Depends(current_actor),
) -> ProjectLatestSnapshotResponse:
    try:
        snapshot = get_latest_project_snapshot(project_id=project_id)
    except Exception as err:
        raise _http_500("Project latest snapshot failed", err) from err
    return ProjectLatestSnapshotResponse(ok=True, snapshot=snapshot)


@router.get("/api/projects/{project_id}/repo/tree", response_model=ProjectRepoTreeResponse)
def project_repo_tree(
    project_id: str,
    path: str = Query("", description="Folder path inside latest project snapshot"),
    _: Dict[str, Any] = Depends(current_actor),
) -> ProjectRepoTreeResponse:
    snapshot = _get_latest_snapshot_or_404(project_id)
    try:
        clean_path, items = list_project_tree(snapshot=snapshot, path=path)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    return ProjectRepoTreeResponse(
        ok=True,
        project_id=project_id,
        snapshot_id=str(snapshot.get("id", "")),
        path=clean_path,
        items=items,
    )


@router.get("/api/projects/{project_id}/repo/file", response_model=ProjectRepoFileResponse)
def project_repo_file(
    project_id: str,
    path: str = Query(..., description="File path inside latest project snapshot"),
    _: Dict[str, Any] = Depends(current_actor),
) -> ProjectRepoFileResponse:
    snapshot = _get_latest_snapshot_or_404(project_id)
    try:
        content = read_project_file(snapshot=snapshot, path=path)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    return ProjectRepoFileResponse(
        ok=True,
        project_id=project_id,
        snapshot_id=str(snapshot.get("id", "")),
        path=path.strip().strip("/"),
        content=content,
    )

