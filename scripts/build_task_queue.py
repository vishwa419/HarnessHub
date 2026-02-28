#!/usr/bin/env python3
from __future__ import annotations

import json
import glob
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def read_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    rows: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except Exception:
            continue
    return rows


def _path_prefix(glob_path: str) -> str:
    for token in ("**", "*", "{"):
        idx = glob_path.find(token)
        if idx != -1:
            return glob_path[:idx].rstrip("/")
    return glob_path.rstrip("/")


def _scope_has_real_files(repo_root: Path, scope_files: List[str]) -> bool:
    for pattern in scope_files:
        abs_pattern = str((repo_root / pattern).resolve())
        matches = glob.glob(abs_pattern, recursive=True)
        for match in matches:
            p = Path(match)
            if p.is_file():
                return True
        # If pattern is just a path prefix, count files under it.
        prefix = _path_prefix(pattern)
        if prefix:
            base = (repo_root / prefix).resolve()
            if base.exists() and base.is_dir():
                for child in base.rglob("*"):
                    if child.is_file():
                        return True
    return False


def build_queue(repo_root: Path) -> Dict[str, Any]:
    task_dag = read_json(repo_root / "harness/generated/TaskDAG.json")
    runs = read_jsonl(repo_root / "harness/state/TaskRuns.jsonl")
    nodes = task_dag.get("nodes", [])
    edges = task_dag.get("edges", [])

    deps: Dict[str, List[str]] = {}
    for node in nodes:
        deps[node["taskId"]] = []
    for edge in edges:
        deps.setdefault(edge["toTaskId"], []).append(edge["fromTaskId"])

    latest_run: Dict[str, Dict[str, Any]] = {}
    for run in runs:
        task_id = run.get("taskId")
        ts = run.get("timestamp", "")
        if not task_id:
            continue
        prev = latest_run.get(task_id)
        if not prev or ts >= prev.get("timestamp", ""):
            latest_run[task_id] = run

    status_by_task: Dict[str, str] = {}
    for node in nodes:
        task_id = node["taskId"]
        run = latest_run.get(task_id)
        if run:
            run_status = run.get("status")
            if run_status == "Passed":
                if _scope_has_real_files(repo_root, node.get("scopeFiles", [])):
                    status_by_task[task_id] = "Done"
                else:
                    status_by_task[task_id] = "Pending"
            elif run_status == "Running":
                status_by_task[task_id] = "Running"
            elif run_status == "FailedValidation":
                status_by_task[task_id] = "Failed"
            else:
                status_by_task[task_id] = "Pending"
        else:
            status_by_task[task_id] = "Pending"

    # Resolve dependency-based readiness.
    for node in nodes:
        task_id = node["taskId"]
        if status_by_task[task_id] in ("Done", "Running", "Failed"):
            continue
        blockers = deps.get(task_id, [])
        if all(status_by_task.get(dep) == "Done" for dep in blockers):
            status_by_task[task_id] = "Ready"
        else:
            status_by_task[task_id] = "Blocked"

    queue_items: List[Dict[str, Any]] = []
    for dag_index, node in enumerate(nodes):
        task_id = node["taskId"]
        queue_items.append(
            {
                "taskId": task_id,
                "moduleId": node.get("moduleId"),
                "title": node.get("title"),
                "status": status_by_task[task_id],
                "dependencies": deps.get(task_id, []),
                "scopeFiles": node.get("scopeFiles", []),
                "dagIndex": dag_index,
            }
        )

    ready = sorted(
        [q for q in queue_items if q["status"] == "Ready"],
        key=lambda item: item.get("dagIndex", 0),
    )
    summary = {
        "ready": len(ready),
        "blocked": sum(1 for q in queue_items if q["status"] == "Blocked"),
        "running": sum(1 for q in queue_items if q["status"] == "Running"),
        "done": sum(1 for q in queue_items if q["status"] == "Done"),
        "failed": sum(1 for q in queue_items if q["status"] == "Failed"),
    }
    return {
        "version": "1.0",
        "generatedAt": now_iso(),
        "summary": summary,
        "nextTaskIds": [q["taskId"] for q in ready],
        "items": queue_items,
    }


def main() -> int:
    repo_root = Path(__file__).resolve().parents[1]
    queue = build_queue(repo_root)
    out_path = repo_root / "harness/state/TaskQueue.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(queue, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(queue["summary"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
