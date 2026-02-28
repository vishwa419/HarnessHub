#!/usr/bin/env python3
"""
Generate HarnessHub artifacts from harness intent files.

Outputs:
- harness/generated/SystemGraph.json
- harness/generated/ImpactMap.json
- harness/generated/TaskDAG.json
- harness/state/SystemState.json
- harness/state/TaskRuns.jsonl
- harness/state/FlowTelemetry.jsonl
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Dict, List, Tuple

import yaml

# Allow running this file directly without requiring external PYTHONPATH setup.
SCRIPT_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(SCRIPT_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(SCRIPT_REPO_ROOT))

from backend.app.harness_contract import contract_source_items, load_contract
from scripts.generate_harness_utils import (
    ensure_jsonl_exists,
    maybe_generate_task_hints_with_openai,
    now_iso,
    telemetry_events,
    write_json,
    write_jsonl,
)


def load_yaml(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError(f"Expected YAML object in {path}, got {type(data)}")
    return data


def stable_hash(items: List[Tuple[str, str]]) -> str:
    joined = "\n".join(f"{name}:{content}" for name, content in sorted(items))
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def path_root_prefix(glob_path: str) -> str:
    prefix = re.split(r"[*{]", glob_path, maxsplit=1)[0]
    return prefix.rstrip("/")


def parse_changed_files(args: argparse.Namespace) -> List[str]:
    if args.changed_files:
        return [x.strip() for x in args.changed_files.split(",") if x.strip()]
    if args.changed_files_file:
        fpath = Path(args.changed_files_file)
        if not fpath.exists():
            raise FileNotFoundError(f"Changed files list not found: {fpath}")
        lines = fpath.read_text(encoding="utf-8").splitlines()
        return [x.strip() for x in lines if x.strip()]
    return []


def build_system_graph(
    *,
    system_cfg: Dict[str, Any],
    modules: List[Dict[str, Any]],
    source_items: List[Tuple[str, str]],
) -> Dict[str, Any]:
    module_lookup = {m["module"]["id"]: m for m in modules}
    graph_nodes = []
    for reg in system_cfg.get("module_registry", []):
        mid = reg.get("module_id")
        mod = module_lookup.get(mid, {})
        mbody = mod.get("module", {})
        graph_nodes.append(
            {
                "nodeId": mid,
                "name": mbody.get("name", mid),
                "owners": mbody.get("owners", []),
                "pathRoots": reg.get("path_roots", []),
                "dependsOn": mbody.get("dependencies", {}).get("depends_on", []),
            }
        )

    return {
        "graphVersion": "1.0",
        "systemId": system_cfg.get("system", {}).get("id", "system.unknown"),
        "name": system_cfg.get("system", {}).get("name", "Unknown"),
        "compiledAt": now_iso(),
        "inputHash": stable_hash(source_items),
        "nodes": graph_nodes,
        "edges": system_cfg.get("allowed_dependency_edges", []),
        "workflowOrder": system_cfg.get("workflow_order", []),
    }


def map_impacts(
    changed_files: List[str], system_cfg: Dict[str, Any]
) -> Tuple[List[Dict[str, Any]], List[str], bool]:
    impacted: Dict[str, List[str]] = {}
    unknown = []
    for fpath in changed_files:
        matched = False
        for mod in system_cfg.get("module_registry", []):
            module_id = mod.get("module_id")
            roots = mod.get("path_roots", [])
            for root in roots:
                if fpath.startswith(path_root_prefix(root)):
                    impacted.setdefault(module_id, []).append(fpath)
                    matched = True
                    break
            if matched:
                break
        if not matched:
            unknown.append(fpath)

    impacted_modules = [
        {
            "moduleId": mid,
            "changedPaths": sorted(paths),
            "direct": True,
        }
        for mid, paths in sorted(impacted.items())
    ]
    if unknown:
        impacted_modules.append(
            {
                "moduleId": "module.unknown",
                "changedPaths": sorted(unknown),
                "direct": True,
            }
        )

    module_ids = [x["moduleId"] for x in impacted_modules if x["moduleId"] != "module.unknown"]
    cross_module = len(module_ids) > 1
    return impacted_modules, module_ids, cross_module


def build_task_dag(
    system_cfg: Dict[str, Any],
    impacted_module_ids: List[str],
    modules: List[Dict[str, Any]],
    changed_files: List[str],
    commit_sha: str,
    ai_task_hints: Dict[str, Any] | None,
) -> Dict[str, Any]:
    module_map = {m["module"]["id"]: m["module"] for m in modules}
    workflow_order = [
        module_id for module_id in system_cfg.get("workflow_order", []) if module_id in module_map
    ]
    if not workflow_order:
        workflow_order = sorted(module_map.keys())
    if impacted_module_ids:
        target_module_ids = [module_id for module_id in workflow_order if module_id in set(impacted_module_ids)]
        task_kind = "change"
    else:
        target_module_ids = workflow_order
        task_kind = "build"
    nodes = []
    edges = []
    task_id_by_module: Dict[str, str] = {}

    def would_introduce_cycle(from_task: str, to_task: str) -> bool:
        graph = defaultdict(list)
        for edge in edges:
            graph[edge["fromTaskId"]].append(edge["toTaskId"])
        graph[from_task].append(to_task)
        q = deque([to_task])
        seen = set()
        while q:
            cur = q.popleft()
            if cur == from_task:
                return True
            if cur in seen:
                continue
            seen.add(cur)
            for nxt in graph.get(cur, []):
                if nxt not in seen:
                    q.append(nxt)
        return False

    for module_id in target_module_ids:
        mod = module_map.get(module_id, {})
        slug = module_id.replace("module.", "")
        hint = (ai_task_hints or {}).get(module_id, {})
        if task_kind == "change":
            title = hint.get("title") or f"Update {mod.get('name', slug)}"
        else:
            title = hint.get("title") or f"Build {mod.get('name', slug)}"
        goal = hint.get("goal") or (
            mod.get("intent", {}).get("goals", ["Apply impacted changes safely"])[0]
        )
        acceptance = hint.get("acceptanceCriteria") or mod.get("intent", {}).get(
            "acceptance_defaults", []
        )
        if task_kind == "change":
            module_files = [
                f
                for f in changed_files
                if any(
                    f.startswith(path_root_prefix(p))
                    for p in mod.get("boundaries", {}).get("owned_paths", [])
                )
            ]
            if not module_files:
                module_files = mod.get("boundaries", {}).get("owned_paths", [])
        else:
            module_files = mod.get("boundaries", {}).get("owned_paths", [])

        if task_kind == "change":
            change_seed = f"{commit_sha}:{module_id}:{','.join(sorted(module_files))}"
            change_id = hashlib.sha256(change_seed.encode("utf-8")).hexdigest()[:8]
            task_id = f"task.{slug}.{task_kind}.{change_id}"
        else:
            task_id = f"task.{slug}.{task_kind}"
        task_id_by_module[module_id] = task_id

        nodes.append(
            {
                "taskId": task_id,
                "moduleId": module_id,
                "title": title,
                "goal": goal,
                "scopeFiles": sorted(module_files),
                "constraints": mod.get("intent", {}).get("invariants", []),
                "acceptanceCriteria": acceptance,
                "status": "Executable",
            }
        )

    targeted_set = set(target_module_ids)
    edge_keys = set()
    for node in nodes:
        module_id = node["moduleId"]
        deps = module_map.get(module_id, {}).get("dependencies", {}).get("depends_on", [])
        for dep in deps:
            if dep in targeted_set:
                from_task = task_id_by_module[dep]
                to_task = node["taskId"]
                edge_key = (from_task, to_task)
                if edge_key not in edge_keys:
                    edge_keys.add(edge_key)
                    edges.append(
                        {
                            "fromTaskId": from_task,
                            "toTaskId": to_task,
                            "reason": "module-dependency",
                        }
                    )

    # Enforce deterministic serial progression by declared workflow order.
    for i in range(1, len(target_module_ids)):
        from_mod = target_module_ids[i - 1]
        to_mod = target_module_ids[i]
        from_task = task_id_by_module[from_mod]
        to_task = task_id_by_module[to_mod]
        edge_key = (from_task, to_task)
        if edge_key not in edge_keys:
            if would_introduce_cycle(from_task, to_task):
                continue
            edge_keys.add(edge_key)
            edges.append(
                {
                    "fromTaskId": from_task,
                    "toTaskId": to_task,
                    "reason": "workflow-order",
                }
            )

    blocked_targets = {e["toTaskId"] for e in edges}
    for node in nodes:
        if node["taskId"] in blocked_targets:
            node["status"] = "Blocked"

    return {
        "dagVersion": "1.0",
        "createdAt": now_iso(),
        "nodes": nodes,
        "edges": edges,
    }


def build_system_state(system_graph: Dict[str, Any], task_dag: Dict[str, Any]) -> Dict[str, Any]:
    task_by_module = {node["moduleId"]: node for node in task_dag.get("nodes", [])}
    nodes = []
    for n in system_graph.get("nodes", []):
        module_id = n["nodeId"]
        task = task_by_module.get(module_id)
        # Initial generation is a planning artifact only; true runtime status is projected from TaskRuns.
        if task and task.get("status") == "Running":
            state = "InProgress"
        else:
            state = "NotImplemented"
        nodes.append(
            {
                "nodeId": module_id,
                "state": state,
                "lastTaskId": task.get("taskId") if task else None,
                "blockingViolations": 0,
            }
        )

    totals = len(nodes) or 1
    validated = sum(1 for n in nodes if n["state"] == "Validated")
    violating = sum(1 for n in nodes if n["state"] == "Violating")
    in_progress = sum(1 for n in nodes if n["state"] == "InProgress")

    return {
        "stateVersion": "1.0",
        "updatedAt": now_iso(),
        "nodes": nodes,
        "health": {
            "validatedPct": round((validated / totals) * 100, 2),
            "violatingCount": violating,
            "inProgressCount": in_progress,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate HarnessHub artifacts from intent YAMLs")
    parser.add_argument(
        "--repo-root",
        default=".",
        help="Repository root containing harness/ directory (default: current directory)",
    )
    parser.add_argument(
        "--changed-files",
        default="",
        help="Comma-separated changed files to map into impact and DAG artifacts",
    )
    parser.add_argument(
        "--changed-files-file",
        default="",
        help="Path to newline-delimited changed files list",
    )
    parser.add_argument("--commit-sha", default="local-dev", help="Commit SHA for generated metadata")
    parser.add_argument(
        "--no-openai",
        action="store_true",
        help="Disable OpenAI-assisted task hint generation",
    )
    args = parser.parse_args()

    repo_root = Path(args.repo_root).resolve()
    harness = repo_root / "harness"
    if not harness.exists():
        raise FileNotFoundError(f"harness directory not found under {repo_root}")

    contract = load_contract(repo_root)
    paths = contract["paths"]
    system_path = paths["system"]
    rules_path = paths["rules"]
    module_paths = paths["module_files"]

    if not system_path.exists():
        raise FileNotFoundError(f"System contract file not found: {system_path}")
    if not rules_path.exists():
        raise FileNotFoundError(f"Rules contract file not found: {rules_path}")
    if not module_paths:
        raise FileNotFoundError("No module intent files found under harness/modules/*/module.yaml")

    system_cfg = contract["system"]
    rules_cfg = contract["rules"]
    modules = contract["modules"]
    changed_files = parse_changed_files(args)

    source_items: List[Tuple[str, str]] = contract_source_items(repo_root)
    readme_path = repo_root / "README.md"
    if readme_path.exists():
        source_items.append(("README.md", readme_path.read_text(encoding="utf-8")))

    system_graph = build_system_graph(
        system_cfg=system_cfg,
        modules=modules,
        source_items=source_items,
    )

    impacted_modules, impacted_module_ids, cross_module = map_impacts(changed_files, system_cfg)
    impact_map = {
        "reportVersion": "1.0",
        "generatedAt": now_iso(),
        "commit": {"sha": args.commit_sha},
        "changedFiles": changed_files,
        "impactedModules": impacted_modules,
        "impactedNodes": impacted_module_ids,
        "risk": {
            "level": "high" if cross_module else ("medium" if impacted_module_ids else "low"),
            "reasons": ["cross-module impact"] if cross_module else [],
            "crossModule": cross_module,
        },
    }

    ai_task_hints = maybe_generate_task_hints_with_openai(
        system_cfg=system_cfg,
        modules=modules,
        impacted_module_ids=impacted_module_ids,
        changed_files=changed_files,
        use_openai=(not args.no_openai),
    )

    task_dag = build_task_dag(
        system_cfg=system_cfg,
        impacted_module_ids=impacted_module_ids,
        modules=modules,
        changed_files=changed_files,
        commit_sha=args.commit_sha,
        ai_task_hints=ai_task_hints,
    )
    system_state = build_system_state(system_graph, task_dag)

    artifacts = system_cfg.get("artifacts", {})
    generated = artifacts.get("generated", {})
    state = artifacts.get("state", {})

    system_graph_path = repo_root / generated.get("system_graph", "harness/generated/SystemGraph.json")
    impact_map_path = repo_root / generated.get("impact_map", "harness/generated/ImpactMap.json")
    task_dag_path = repo_root / generated.get("task_dag", "harness/generated/TaskDAG.json")
    system_state_path = repo_root / state.get("system_state", "harness/state/SystemState.json")
    task_runs_path = repo_root / state.get("task_runs", "harness/state/TaskRuns.jsonl")
    flow_telemetry_path = repo_root / state.get("flow_telemetry", "harness/state/FlowTelemetry.jsonl")

    write_json(system_graph_path, system_graph)
    write_json(impact_map_path, impact_map)
    write_json(task_dag_path, task_dag)
    write_json(system_state_path, system_state)
    ensure_jsonl_exists(task_runs_path)
    write_jsonl(
        flow_telemetry_path,
        telemetry_events(
            impacted_modules=impacted_modules,
            task_dag=task_dag,
            commit_sha=args.commit_sha,
            harness_id=system_cfg.get("system", {}).get("id", "system.unknown"),
        ),
        append=True,
    )

    print("Generated:")
    print(f"- {system_graph_path}")
    print(f"- {impact_map_path}")
    print(f"- {task_dag_path}")
    print(f"- {system_state_path}")
    print(f"- {task_runs_path}")
    print(f"- {flow_telemetry_path}")
    print(f"- rules loaded: {len(rules_cfg.get('rules', []))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
