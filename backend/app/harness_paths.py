from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

ARTIFACT_MAP = {
    "system_graph": REPO_ROOT / "harness/generated/SystemGraph.json",
    "impact_map": REPO_ROOT / "harness/generated/ImpactMap.json",
    "task_dag": REPO_ROOT / "harness/generated/TaskDAG.json",
    "system_state": REPO_ROOT / "harness/state/SystemState.json",
    "validation_report": REPO_ROOT / "harness/state/ValidationReport.json",
    "autonomy_report": REPO_ROOT / "harness/state/AutonomyReport.json",
    "build_activity_report": REPO_ROOT / "harness/state/BuildActivityReport.json",
    "executor_report": REPO_ROOT / "harness/state/ExecutorReport.json",
    "executor_loop_report": REPO_ROOT / "harness/state/ExecutorLoopReport.json",
    "task_queue": REPO_ROOT / "harness/state/TaskQueue.json",
    "execution_manifest": REPO_ROOT / "harness/state/ExecutionManifest.json",
    "intent_drafts": REPO_ROOT / "harness/state/IntentDrafts.json",
    "commit_gate_report": REPO_ROOT / "harness/state/CommitGateReport.json",
    "commit_errors_log": REPO_ROOT / "harness/state/commit-errors.log",
}

