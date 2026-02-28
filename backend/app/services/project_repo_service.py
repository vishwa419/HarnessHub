from __future__ import annotations

from typing import Any, Dict, List, Tuple

import yaml


def _snapshot_files(snapshot: Dict[str, Any]) -> Dict[str, str]:
    hs = snapshot.get("harness_state", {}) if isinstance(snapshot, dict) else {}
    project = hs.get("project", {}) if isinstance(hs, dict) else {}
    system = hs.get("system", {}) if isinstance(hs, dict) else {}
    rules = hs.get("rules", {}) if isinstance(hs, dict) else {}
    workflow = hs.get("workflow", {}) if isinstance(hs, dict) else {}
    modules = hs.get("modules", {}) if isinstance(hs, dict) else {}

    files: Dict[str, str] = {
        "harness/project.yaml": yaml.safe_dump(project, sort_keys=False),
        "harness/system.yaml": yaml.safe_dump(system, sort_keys=False),
        "harness/rules.global.yaml": yaml.safe_dump(rules, sort_keys=False),
        "harness/workflows/execution.yaml": yaml.safe_dump(workflow, sort_keys=False),
        "logs/snapshot.json": yaml.safe_dump(
            {
                "id": snapshot.get("id"),
                "source": snapshot.get("source"),
                "created_at": snapshot.get("created_at"),
                "metadata": snapshot.get("metadata", {}),
            },
            sort_keys=False,
        ),
    }
    if isinstance(modules, dict):
        for slug, doc in modules.items():
            files[f"harness/modules/{slug}/module.yaml"] = yaml.safe_dump(doc or {}, sort_keys=False)
    return files


def list_project_tree(snapshot: Dict[str, Any], path: str = "") -> Tuple[str, List[Dict[str, str]]]:
    clean = str(path or "").strip().strip("/")
    files = _snapshot_files(snapshot)
    prefix = f"{clean}/" if clean else ""
    children: Dict[str, str] = {}
    for full in files.keys():
        if clean and not full.startswith(prefix):
            continue
        rest = full[len(prefix) :] if prefix else full
        if not rest:
            continue
        part = rest.split("/", 1)[0]
        child_type = "dir" if "/" in rest else "file"
        children[part] = child_type if children.get(part) != "dir" else "dir"
    out = [{"name": k, "path": f"{prefix}{k}".strip("/"), "type": v} for k, v in sorted(children.items())]
    return clean, out


def read_project_file(snapshot: Dict[str, Any], path: str) -> str:
    clean = str(path or "").strip().strip("/")
    if not clean:
        raise ValueError("path is required")
    files = _snapshot_files(snapshot)
    if clean not in files:
        raise ValueError("file not found in snapshot")
    return files[clean]

