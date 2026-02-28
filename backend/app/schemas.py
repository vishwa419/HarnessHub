from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    display_name: Optional[str] = None


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: str


class UserResponse(BaseModel):
    id: str
    email: str
    display_name: Optional[str]


class GenerateRequest(BaseModel):
    commit_sha: str = "local-dev"
    changed_files: List[str] = []


class ArtifactResponse(BaseModel):
    name: str
    data: Any


class TaskViolation(BaseModel):
    rule_id: str
    severity: str
    message: str


class TaskRunRequest(BaseModel):
    task_id: str
    module_id: str
    changed_files: List[str] = []
    passed: bool = True
    violations: List[TaskViolation] = []


class TaskRunResponse(BaseModel):
    run_id: str
    status: str
    blocked: bool
    violation_count: int
    ai_explanation: str


class ValidationPipelineResponse(BaseModel):
    overall_passed: bool
    components: int


class AutonomyTickRequest(BaseModel):
    commit_sha: str = "auto-tick"
    changed_files: List[str] = []


class AutonomyTickResponse(BaseModel):
    ok: bool
    overall_passed: bool
    action_count: int
    run_id: str
    snapshot_path: str
    auto_claimed_task_id: Optional[str] = None
    blocked_reason: Optional[str] = None
    user_action_required: Optional[str] = None


class HarnessStatusResponse(BaseModel):
    overall_passed: bool
    module_count: int
    task_count: int
    open_actions: int


class TaskQueueResponse(BaseModel):
    ready: int
    blocked: int
    running: int
    done: int
    failed: int
    next_task_ids: List[str]


class ClaimNextTaskRequest(BaseModel):
    module_id: Optional[str] = None


class CompleteTaskRequest(BaseModel):
    task_id: str
    module_id: str
    passed: bool = True
    violations: List[TaskViolation] = []


class ExecutorRunRequest(BaseModel):
    module_id: Optional[str] = None


class ExecutorRunResponse(BaseModel):
    ok: bool
    executed: bool
    run_id: str
    task_id: Optional[str] = None
    module_id: Optional[str] = None
    status: str
    summary: str


class ExecutorLoopRequest(BaseModel):
    max_steps: int = 3
    module_id: Optional[str] = None
    stop_on_failure: bool = True


class ExecutorLoopResponse(BaseModel):
    ok: bool
    loop_id: str
    steps_executed: int
    stopped_reason: str


class IntentDraftRequest(BaseModel):
    file_path: str
    content: str


class IntentDraftResponse(BaseModel):
    draft_id: str
    file_path: str
    updated_at: str


class IntentReviewRequest(BaseModel):
    draft_id: str


class IntentReviewResponse(BaseModel):
    allow_commit: bool
    summary: str
    conflicts: List[str]
    violations: List[Dict[str, Any]]
    report_path: str


class IntentApplyRequest(BaseModel):
    draft_id: str
    override: bool = False


class IntentApplyResponse(BaseModel):
    ok: bool
    applied: bool
    file_path: str
    run_id: Optional[str] = None
    blocked_reason: Optional[str] = None
    user_action_required: Optional[str] = None


class ProjectInitRequest(BaseModel):
    name: str = "HarnessHub Project"
    backend: str = "python-fastapi"
    frontend: str = "javascript-vite"
    package_manager_backend: str = "pip"
    package_manager_frontend: str = "npm"


class ProjectInitResponse(BaseModel):
    ok: bool
    name: str
    project_path: str
    system_path: str
    repo_path: Optional[str] = None
    project_key: Optional[str] = None
    project_id: Optional[str] = None
    snapshot_id: Optional[str] = None


class ProjectBootstrapPromptRequest(BaseModel):
    name: str = "HarnessHub Project"
    description: str
    backend: str = "python-fastapi"
    frontend: str = "javascript-vite"
    package_manager_backend: str = "pip"
    package_manager_frontend: str = "npm"


class ProjectBootstrapPromptResponse(BaseModel):
    ok: bool
    name: str
    project_path: str
    system_path: str
    repo_path: Optional[str] = None
    project_key: Optional[str] = None
    generated_files: List[str]
    module_count: int
    project_id: Optional[str] = None
    snapshot_id: Optional[str] = None


class ProjectWizardProposalRequest(BaseModel):
    name: str = "HarnessHub Project"
    project_structure: str = "modular-monorepo"
    modules: List[str] = []
    tech_stack: str = "python-fastapi + javascript-vite + postgresql"
    description: str
    rules: str = ""
    line_limit: int = 500
    function_length_limit: int = 80
    lint_rules: str = ""
    module_split_rules: str = ""


class ProjectWizardProposalResponse(BaseModel):
    ok: bool
    name: str
    proposed_modules: List[str]
    proposed_folder_structure: List[str]
    rationale: str = ""


class ProjectSummary(BaseModel):
    id: str
    project_key: str
    name: str
    snapshot_count: int = 0
    current_profile: Dict[str, Any] = {}
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class ProjectSnapshotSummary(BaseModel):
    id: str
    project_id: str
    source: str
    actor_email: Optional[str] = None
    profile: Dict[str, Any] = {}
    metadata: Dict[str, Any] = {}
    created_at: Optional[datetime] = None


class ProjectListResponse(BaseModel):
    ok: bool
    projects: List[ProjectSummary]


class ProjectSnapshotsResponse(BaseModel):
    ok: bool
    snapshots: List[ProjectSnapshotSummary]


class ProjectLatestSnapshotResponse(BaseModel):
    ok: bool
    snapshot: Optional[Dict[str, Any]] = None


class GitHubInspirationItem(BaseModel):
    full_name: str
    html_url: str
    description: Optional[str] = None
    stars: int = 0
    language: Optional[str] = None


class ProjectExploreResponse(BaseModel):
    ok: bool
    query: str
    projects: List[ProjectSummary]
    github: List[GitHubInspirationItem]


class GitHubRepoTreeItem(BaseModel):
    name: str
    path: str
    type: str
    size: int = 0
    html_url: Optional[str] = None
    download_url: Optional[str] = None


class GitHubRepoTreeResponse(BaseModel):
    ok: bool
    repo: str
    path: str
    items: List[GitHubRepoTreeItem]


class GitHubRepoFileResponse(BaseModel):
    ok: bool
    repo: str
    path: str
    name: str
    size: int = 0
    content: str
    html_url: Optional[str] = None


class ProjectRepoTreeItem(BaseModel):
    name: str
    path: str
    type: str


class ProjectRepoTreeResponse(BaseModel):
    ok: bool
    project_id: str
    snapshot_id: str
    path: str
    items: List[ProjectRepoTreeItem]


class ProjectRepoFileResponse(BaseModel):
    ok: bool
    project_id: str
    snapshot_id: str
    path: str
    content: str
