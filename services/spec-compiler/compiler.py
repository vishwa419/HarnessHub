from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List

import yaml
from backend.app.harness_contract import load_contract


def _read_yaml(path: Path) -> Dict[str, Any]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return raw if isinstance(raw, dict) else {}


def _stable_hash(inputs: List[str]) -> str:
    payload = "\n".join(inputs)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def compile_system_graph(repo_root: Path) -> Dict[str, Any]:
    contract = load_contract(repo_root)
    system = contract.get("system", {})
    modules = contract.get("modules", [])
    readme = (repo_root / "README.md").read_text(encoding="utf-8")

    hash_inputs = [readme, json.dumps(system, sort_keys=True)] + [json.dumps(m, sort_keys=True) for m in modules]
    input_hash = _stable_hash(hash_inputs)

    nodes = []
    modules_by_id = {m.get("module", {}).get("id"): m.get("module", {}) for m in modules}
    for reg in system.get("module_registry", []):
        module_id = reg.get("module_id")
        mod = modules_by_id.get(module_id, {})
        nodes.append(
            {
                "nodeId": module_id,
                "name": mod.get("name", module_id),
                "pathRoots": reg.get("path_roots", []),
                "dependsOn": mod.get("dependencies", {}).get("depends_on", []),
            }
        )

    return {
        "graphVersion": "1.0",
        "systemId": system.get("system", {}).get("id", "system.unknown"),
        "inputHash": input_hash,
        "nodes": nodes,
        "edges": system.get("allowed_dependency_edges", []),
        "workflowOrder": system.get("workflow_order", []),
    }

