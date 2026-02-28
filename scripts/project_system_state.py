#!/usr/bin/env python3
from __future__ import annotations

import json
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


def project(repo_root: Path) -> Dict[str, Any]:
    system_graph = read_json(repo_root / "harness/generated/SystemGraph.json")
    task_queue = read_json(repo_root / "harness/state/TaskQueue.json")
    runs = read_jsonl(repo_root / "harness/state/TaskRuns.jsonl")

    latest_by_module: Dict[str, Dict[str, Any]] = {}
    for run in runs:
        module_id = run.get("moduleId")
        if not module_id:
            continue
        ts = run.get("timestamp", "")
        prev = latest_by_module.get(module_id)
        if not prev or ts >= prev.get("timestamp", ""):
            latest_by_module[module_id] = run

    queue_items = {i.get("moduleId"): i for i in task_queue.get("items", []) if i.get("moduleId")}
    nodes = []
    violating_count = 0
    in_progress_count = 0
    validated_count = 0

    for module in system_graph.get("nodes", []):
        module_id = module.get("nodeId")
        run = latest_by_module.get(module_id, {})
        queue = queue_items.get(module_id, {})
        run_status = run.get("status")
        queue_status = queue.get("status")

        if run_status == "Passed":
            state = "Validated"
        elif run_status == "FailedValidation":
            state = "Violating"
        elif run_status == "Running" or queue_status in ("Ready", "Running", "Blocked"):
            state = "InProgress"
        else:
            state = "NotImplemented"

        if state == "Violating":
            violating_count += 1
        if state == "InProgress":
            in_progress_count += 1
        if state == "Validated":
            validated_count += 1

        nodes.append(
            {
                "nodeId": module_id,
                "state": state,
                "lastTaskId": queue.get("taskId"),
                "blockingViolations": 1 if state == "Violating" else 0,
            }
        )

    total = len(nodes) or 1
    return {
        "stateVersion": "1.0",
        "updatedAt": now_iso(),
        "nodes": nodes,
        "health": {
            "validatedPct": round((validated_count / total) * 100, 2),
            "violatingCount": violating_count,
            "inProgressCount": in_progress_count,
        },
    }


def main() -> int:
    repo_root = Path(__file__).resolve().parents[1]
    state = project(repo_root)
    out_path = repo_root / "harness/state/SystemState.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(state["health"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
