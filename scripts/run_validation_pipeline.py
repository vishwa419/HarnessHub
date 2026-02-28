#!/usr/bin/env python3
from __future__ import annotations

import json
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

import yaml


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def read_yaml(path: Path) -> Dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def get_by_path(data: Dict[str, Any], dotted_path: str) -> Any:
    curr: Any = data
    for part in dotted_path.split("."):
        if isinstance(curr, dict) and part in curr:
            curr = curr[part]
        else:
            raise KeyError(dotted_path)
    return curr


def check_dag_acyclic(task_dag: Dict[str, Any]) -> Tuple[bool, str]:
    nodes = [n.get("taskId") for n in task_dag.get("nodes", [])]
    edges = task_dag.get("edges", [])
    graph = defaultdict(list)
    indegree = defaultdict(int)
    for node in nodes:
        indegree[node] = 0
    for edge in edges:
        src = edge.get("fromTaskId")
        dst = edge.get("toTaskId")
        if src in indegree and dst in indegree:
            graph[src].append(dst)
            indegree[dst] += 1
    queue = deque([n for n in nodes if indegree[n] == 0])
    visited = 0
    while queue:
        cur = queue.popleft()
        visited += 1
        for nxt in graph[cur]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                queue.append(nxt)
    if visited == len(nodes):
        return True, "DAG is acyclic"
    return False, "Cycle detected in task DAG"


def evaluate_criterion(repo_root: Path, criterion: Dict[str, Any]) -> Dict[str, Any]:
    ctype = criterion.get("type")
    artifact_rel = criterion.get("artifact", "")
    artifact = repo_root / artifact_rel if artifact_rel else None
    result = {
        "id": criterion.get("id", "unknown"),
        "type": ctype,
        "passed": False,
        "message": "",
        "artifact": artifact_rel,
    }

    try:
        if ctype == "artifact_exists":
            passed = bool(artifact and artifact.exists())
            result["passed"] = passed
            result["message"] = "Artifact exists" if passed else "Artifact missing"
            return result

        if not artifact or not artifact.exists():
            result["message"] = "Artifact missing"
            return result

        if ctype == "json_key_exists":
            data = read_json(artifact)
            get_by_path(data, criterion["path"])
            result["passed"] = True
            result["message"] = f"Found key path {criterion['path']}"
            return result

        if ctype == "json_array_min_length":
            data = read_json(artifact)
            arr = get_by_path(data, criterion["path"])
            min_len = int(criterion.get("min", 1))
            passed = isinstance(arr, list) and len(arr) >= min_len
            result["passed"] = passed
            result["message"] = (
                f"Array length {len(arr)} >= {min_len}" if passed else f"Array length too small at {criterion['path']}"
            )
            return result

        if ctype == "dag_acyclic":
            task_dag = read_json(artifact)
            passed, msg = check_dag_acyclic(task_dag)
            result["passed"] = passed
            result["message"] = msg
            return result

        if ctype == "yaml_enabled_rule_count_min":
            data = read_yaml(artifact)
            rules = data.get("rules", [])
            enabled = [r for r in rules if r.get("enabled")]
            minimum = int(criterion.get("min", 1))
            passed = len(enabled) >= minimum
            result["passed"] = passed
            result["message"] = (
                f"Enabled rules {len(enabled)} >= {minimum}"
                if passed
                else f"Enabled rules {len(enabled)} < {minimum}"
            )
            return result

        if ctype == "yaml_key_exists":
            data = read_yaml(artifact)
            get_by_path(data, criterion["path"])
            result["passed"] = True
            result["message"] = f"Found key path {criterion['path']}"
            return result

        if ctype == "json_dependency_exists":
            data = read_json(artifact)
            get_by_path(data, criterion["path"])
            result["passed"] = True
            result["message"] = f"Dependency present at {criterion['path']}"
            return result

        if ctype == "json_value_equals":
            data = read_json(artifact)
            actual = get_by_path(data, criterion["path"])
            expected = criterion.get("expected")
            passed = actual == expected
            result["passed"] = passed
            result["message"] = f"Value matches expected at {criterion['path']}" if passed else (
                f"Value mismatch at {criterion['path']}: expected {expected}, got {actual}"
            )
            return result

        if ctype == "task_queue_ready_consistent":
            data = read_json(artifact)
            items = [i for i in data.get("items", []) if i.get("status") == "Ready"]
            ordered = [i.get("taskId") for i in sorted(items, key=lambda i: i.get("dagIndex", 0))]
            next_ids = data.get("nextTaskIds", [])
            passed = ordered == next_ids
            result["passed"] = passed
            result["message"] = "nextTaskIds match Ready DAG order" if passed else "nextTaskIds mismatch Ready DAG order"
            return result

        if ctype == "system_state_health_consistent":
            data = read_json(artifact)
            nodes = data.get("nodes", [])
            health = data.get("health", {})
            total = len(nodes) or 1
            validated = sum(1 for n in nodes if n.get("state") == "Validated")
            violating = sum(1 for n in nodes if n.get("state") == "Violating")
            in_progress = sum(1 for n in nodes if n.get("state") == "InProgress")
            expected_pct = round((validated / total) * 100, 2)
            passed = (
                float(health.get("validatedPct", -1)) == expected_pct
                and int(health.get("violatingCount", -1)) == violating
                and int(health.get("inProgressCount", -1)) == in_progress
            )
            result["passed"] = passed
            result["message"] = "State health matches node states" if passed else "State health counters are inconsistent"
            return result

        result["message"] = f"Unknown criterion type: {ctype}"
        return result
    except Exception as err:
        result["message"] = f"Check error: {err}"
        return result


def run(repo_root: Path) -> Dict[str, Any]:
    cfg_path = repo_root / "harness/validations/components.yaml"
    cfg = read_yaml(cfg_path)
    components = cfg.get("components", [])
    comp_results: List[Dict[str, Any]] = []

    overall_passed = True
    for comp in components:
        checks = [evaluate_criterion(repo_root, c) for c in comp.get("criteria", [])]
        passed = all(c["passed"] for c in checks)
        comp_results.append(
            {
                "componentId": comp.get("component_id"),
                "passed": passed,
                "checks": checks,
            }
        )
        if not passed:
            overall_passed = False

    report = {
        "version": "1.0",
        "pipeline": cfg.get("pipeline", {}).get("name", "deterministic-component-validation"),
        "generatedAt": now_iso(),
        "overallPassed": overall_passed,
        "components": comp_results,
    }

    output_rel = cfg.get("pipeline", {}).get("output_path", "harness/state/ValidationReport.json")
    output_path = repo_root / output_rel
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    repo_root = Path(__file__).resolve().parents[1]
    report = run(repo_root)
    print(json.dumps({"overallPassed": report["overallPassed"], "components": len(report["components"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
