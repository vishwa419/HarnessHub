from __future__ import annotations

import difflib
import hashlib
from typing import Any, Dict

import yaml
from fastapi import APIRouter, Depends, HTTPException, Query

from ..dependencies import current_actor
from ..db import (
    get_latest_project_artifact,
    get_latest_project_snapshot,
    get_project_intent_draft,
    get_project_intent_file,
    list_project_intent_files,
    upsert_project_intent_draft,
    upsert_project_intent_file,
)
from ..harness_runtime import append_commit_errors, append_flow_event, write_build_activity_report, write_commit_gate_report
from ..openai_client import OpenAIConfigError, review_commit_intent
from ..schemas import (
    IntentApplyRequest,
    IntentApplyResponse,
    IntentDraftRequest,
    IntentDraftResponse,
    IntentReviewRequest,
    IntentReviewResponse,
)
from ..services.execution_service import run_autonomy_cycle

router = APIRouter()


def _deterministic_yaml_violations(file_path: str, content: str, parsed: Any) -> tuple[list[str], list[Dict[str, Any]]]:
    conflicts: list[str] = []
    violations: list[Dict[str, Any]] = []

    def add(msg: str) -> None:
        conflicts.append(msg)
        violations.append({"rule_id": "governance.commit-gate-required", "severity": "error", "message": msg})

    clean_path = str(file_path or "").strip()
    if clean_path.endswith(".yaml"):
        if not str(content or "").strip():
            add("YAML file cannot be empty.")
            return conflicts, violations
        if not isinstance(parsed, dict):
            add("YAML content must parse as an object.")
            return conflicts, violations

    if clean_path == "harness/rules.global.yaml":
        if "version" not in parsed:
            add("rules.global.yaml must include top-level `version`.")
        if "rules" not in parsed or not isinstance(parsed.get("rules"), list):
            add("rules.global.yaml must include top-level `rules` as an array.")
    elif clean_path == "harness/system.yaml":
        if "version" not in parsed:
            add("system.yaml must include top-level `version`.")
        if "systemId" not in parsed:
            add("system.yaml must include top-level `systemId`.")
        if "moduleRegistry" in parsed and not isinstance(parsed.get("moduleRegistry"), list):
            add("system.yaml `moduleRegistry` must be an array when present.")
    elif clean_path == "harness/workflows/execution.yaml":
        if "version" not in parsed:
            add("execution.yaml must include top-level `version`.")
        if "workflows" not in parsed or not isinstance(parsed.get("workflows"), dict):
            add("execution.yaml must include top-level `workflows` as an object.")
    elif clean_path.startswith("harness/modules/") and clean_path.endswith("/module.yaml"):
        if "version" not in parsed:
            add("module.yaml must include top-level `version`.")
        if not isinstance(parsed.get("module"), dict):
            add("module.yaml must include top-level `module` as an object.")
    return conflicts, violations


def _build_unified_diff(before_text: str, after_text: str, path: str) -> str:
    before_lines = (before_text or "").splitlines()
    after_lines = (after_text or "").splitlines()
    diff_lines = list(
        difflib.unified_diff(
            before_lines,
            after_lines,
            fromfile=f"a/{path}",
            tofile=f"b/{path}",
            n=3,
            lineterm="",
        )
    )
    if not diff_lines:
        return ""
    return "\n".join(diff_lines[:300])

def _seed_intent_files_from_snapshot(project_id: str, actor_email: str | None = None) -> None:
    existing = list_project_intent_files(project_id)
    if existing:
        return
    snapshot = get_latest_project_snapshot(project_id)
    if not snapshot:
        return
    state = snapshot.get("harness_state", {}) or {}
    project = state.get("project", {}) or {}
    system = state.get("system", {}) or {}
    rules = state.get("rules", {}) or {}
    workflow = state.get("workflow", {}) or {}
    modules = state.get("modules", {}) or {}

    seed_items = [
        ("harness/project.yaml", yaml.safe_dump(project, sort_keys=False)),
        ("harness/system.yaml", yaml.safe_dump(system, sort_keys=False)),
        ("harness/rules.global.yaml", yaml.safe_dump(rules, sort_keys=False)),
        ("harness/workflows/execution.yaml", yaml.safe_dump(workflow, sort_keys=False)),
    ]
    for module_key, module_payload in modules.items():
        seed_items.append((f"harness/modules/{module_key}/module.yaml", yaml.safe_dump(module_payload or {}, sort_keys=False)))
    for path, content in seed_items:
        content_text = content or ""
        upsert_project_intent_file(
            project_id=project_id,
            path=path,
            content=content_text,
            content_sha256=hashlib.sha256(content_text.encode("utf-8")).hexdigest(),
            source="snapshot",
            updated_by=actor_email,
        )


@router.get("/api/projects/{project_id}/intents/files")
def list_intent_files(project_id: str, user: Dict[str, Any] = Depends(current_actor)) -> Dict[str, Any]:
    _seed_intent_files_from_snapshot(project_id, user.get("email"))
    rows = list_project_intent_files(project_id)
    return {"ok": True, "files": [r.get("path") for r in rows]}


@router.get("/api/projects/{project_id}/intents/file")
def read_intent_file(
    project_id: str,
    file_path: str = Query(..., description="Path under README.md or harness/**/*.yaml"),
    user: Dict[str, Any] = Depends(current_actor),
) -> Dict[str, Any]:
    _seed_intent_files_from_snapshot(project_id, user.get("email"))
    row = get_project_intent_file(project_id, file_path)
    if not row:
        raise HTTPException(status_code=404, detail=f"Intent file not found for project: {file_path}")
    return {"ok": True, "file_path": file_path, "content": row.get("content", "")}


@router.post("/api/projects/{project_id}/intents/drafts", response_model=IntentDraftResponse)
def create_intent_draft(project_id: str, req: IntentDraftRequest, user: Dict[str, Any] = Depends(current_actor)) -> IntentDraftResponse:
    draft_id = hashlib.sha256(f"{project_id}:{req.file_path}:{req.content}".encode("utf-8")).hexdigest()[:12]
    upsert_project_intent_draft(
        project_id=project_id,
        draft_id=draft_id,
        path=req.file_path,
        content=req.content,
        status="draft",
        actor_email=user["email"],
    )
    append_flow_event(
        {"type": "intent_draft_saved", "refs": {"filePath": req.file_path, "draftId": draft_id}, "meta": {"actor": user["email"]}, "projectId": project_id}
    )
    write_build_activity_report(
        {
            "currentTaskId": "task.commitLoop.draft",
            "currentModuleId": "module.commitLoop",
            "status": "draft_saved",
            "message": f"Saved intent draft for {req.file_path}.",
            "projectId": project_id,
        }
    )
    return IntentDraftResponse(draft_id=draft_id, file_path=req.file_path, updated_at="")


@router.post("/api/projects/{project_id}/intents/drafts/review", response_model=IntentReviewResponse)
def review_intent_draft(project_id: str, req: IntentReviewRequest, _: Dict[str, Any] = Depends(current_actor)) -> IntentReviewResponse:
    draft = get_project_intent_draft(project_id, req.draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail=f"Draft not found: {req.draft_id}")

    file_path = str(draft.get("path", ""))
    content = str(draft.get("content", ""))
    baseline_row = get_project_intent_file(project_id, file_path) or {}
    baseline_content = str(baseline_row.get("content", ""))
    proposed_diff = _build_unified_diff(baseline_content, content, file_path)

    conflicts: list[str] = []
    violations: list[Dict[str, Any]] = []
    if file_path.endswith(".yaml"):
        try:
            parsed = yaml.safe_load(content)
            file_conflicts, file_violations = _deterministic_yaml_violations(file_path, content, parsed)
            conflicts.extend(file_conflicts)
            violations.extend(file_violations)
        except Exception as err:
            conflicts.append(f"YAML parse failed: {err}")
            violations.append({"rule_id": "governance.commit-gate-required", "severity": "error", "message": f"YAML parse failed: {err}"})

    system_graph = (get_latest_project_artifact(project_id, "system_graph") or {}).get("payload") or {}
    validation_report = (get_latest_project_artifact(project_id, "validation_report") or {}).get("payload") or {}
    latest_snapshot = get_latest_project_snapshot(project_id) or {}
    harness_state = latest_snapshot.get("harness_state", {}) or {}
    hierarchy_context = {
        "system": harness_state.get("system", {}),
        "rules": harness_state.get("rules", {}),
        "workflow": harness_state.get("workflow", {}),
        "modules": harness_state.get("modules", {}),
    }
    review_data = {
        "harnessId": system_graph.get("systemId", "system.unknown"),
        "draftId": req.draft_id,
        "filePath": file_path,
        "baseContent": baseline_content,
        "proposedContent": content,
        "proposedDiff": proposed_diff,
        "hierarchyContext": hierarchy_context,
        "rules": validation_report,
        "deterministicConflicts": conflicts,
    }
    ai_review = {"allowCommit": True, "summary": "No intent conflicts.", "conflicts": [], "violations": []}
    if not conflicts:
        try:
            ai_review = review_commit_intent(review_data)
        except OpenAIConfigError as err:
            raise HTTPException(status_code=500, detail=str(err)) from err
        except Exception as err:
            ai_review = {
                "allowCommit": False,
                "summary": f"Commit review failed: {err}",
                "conflicts": [f"Review runtime failure: {err}"],
                "violations": [{"rule_id": "governance.commit-gate-required", "severity": "error", "message": str(err)}],
            }
    else:
        ai_review["allowCommit"] = False
        ai_review["summary"] = "Deterministic validation failed before AI review."
        ai_review["conflicts"] = conflicts
        ai_review["violations"] = violations

    report = write_commit_gate_report(
        {
            "draftId": req.draft_id,
            "allowCommit": bool(ai_review.get("allowCommit", False)),
            "summary": str(ai_review.get("summary", "")),
            "reviewedFiles": [file_path],
            "conflicts": list(ai_review.get("conflicts", [])),
            "violations": list(ai_review.get("violations", [])),
            "projectId": project_id,
        }
    )
    upsert_project_intent_draft(
        project_id=project_id,
        draft_id=req.draft_id,
        path=file_path,
        content=content,
        status="reviewed",
        actor_email=None,
        allow_commit=bool(report.get("allowCommit", False)),
        summary=str(report.get("summary", "")),
        review_report=report,
    )
    if not report.get("allowCommit", False):
        append_commit_errors([f"{req.draft_id}: {report.get('summary', 'blocked')}"] + list(report.get("conflicts", [])))
    write_build_activity_report(
        {
            "currentTaskId": "task.commitLoop.review",
            "currentModuleId": "module.commitLoop",
            "status": "reviewed",
            "message": f"Commit gate reviewed draft {req.draft_id}.",
            "projectId": project_id,
        }
    )
    return IntentReviewResponse(
        allow_commit=bool(report.get("allowCommit", False)),
        summary=str(report.get("summary", "")),
        conflicts=list(report.get("conflicts", [])),
        violations=list(report.get("violations", [])),
        report_path="harness/state/CommitGateReport.json",
    )


@router.post("/api/projects/{project_id}/intents/drafts/apply", response_model=IntentApplyResponse)
def apply_reviewed_draft(project_id: str, req: IntentApplyRequest, user: Dict[str, Any] = Depends(current_actor)) -> IntentApplyResponse:
    draft = get_project_intent_draft(project_id, req.draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail=f"Draft not found: {req.draft_id}")
    allow_commit = bool(draft.get("allow_commit", False))
    if not allow_commit and not req.override:
        append_commit_errors([f"{req.draft_id}: apply blocked; override required."])
        return IntentApplyResponse(
            ok=True,
            applied=False,
            file_path=str(draft.get("path", "")),
            blocked_reason="commit_gate_blocked",
            user_action_required="Fix conflicts or set explicit override=true.",
        )
    changed_file = str(draft.get("path", ""))
    changed_content = str(draft.get("content", ""))
    upsert_project_intent_file(
        project_id=project_id,
        path=changed_file,
        content=changed_content,
        content_sha256=hashlib.sha256(changed_content.encode("utf-8")).hexdigest(),
        source="draft_apply",
        updated_by=user.get("email"),
    )
    append_flow_event(
        {"type": "intent_draft_applied", "refs": {"draftId": req.draft_id, "filePath": changed_file}, "meta": {"override": req.override}, "projectId": project_id}
    )
    write_build_activity_report(
        {
            "currentTaskId": "task.commitLoop.apply",
            "currentModuleId": "module.commitLoop",
            "status": "applying",
            "message": f"Applied draft {req.draft_id}; triggering automation pipelines.",
            "projectId": project_id,
        }
    )
    upsert_project_intent_draft(
        project_id=project_id,
        draft_id=req.draft_id,
        path=changed_file,
        content=changed_content,
        status="applied",
        actor_email=user.get("email"),
        allow_commit=True,
        summary="Applied",
        review_report=draft.get("review_report") or {},
    )
    result = run_autonomy_cycle(commit_sha=f"draft-{req.draft_id}", changed_files=[changed_file], project_id=project_id)
    return IntentApplyResponse(
        ok=True,
        applied=True,
        file_path=changed_file,
        run_id=result.get("run_id"),
        blocked_reason=result.get("blocked_reason"),
        user_action_required=result.get("user_action_required"),
    )

