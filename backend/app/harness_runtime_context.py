from __future__ import annotations

import fnmatch
import glob
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List

from .harness_contract import load_contract
from .harness_paths import ARTIFACT_MAP, REPO_ROOT
from .merge_utils import deep_merge

def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _expand_scope_files(scope_files: List[str]) -> List[Path]:
    matched: Dict[str, Path] = {}
    for pattern in scope_files:
        abs_pattern = str((REPO_ROOT / pattern).resolve())
        for match in glob.glob(abs_pattern, recursive=True):
            p = Path(match)
            if p.is_file():
                rel = str(p.resolve().relative_to(REPO_ROOT))
                matched[rel] = p.resolve()
    return [matched[k] for k in sorted(matched.keys())]


def collect_scope_fingerprints(scope_files: List[str]) -> Dict[str, str]:
    fingerprints: Dict[str, str] = {}
    for file_path in _expand_scope_files(scope_files):
        rel = str(file_path.relative_to(REPO_ROOT))
        if rel.startswith("harness/state/") or rel.startswith("harness/generated/"):
            continue
        fingerprints[rel] = _file_sha256(file_path)
    return fingerprints


def compute_scope_change_evidence(before: Dict[str, str], after: Dict[str, str]) -> Dict[str, Any]:
    changed = sorted(path for path in (set(before.keys()) | set(after.keys())) if before.get(path) != after.get(path))
    return {
        "required": True,
        "observedChangedFiles": changed,
        "changedFileCount": len(changed),
        "satisfied": len(changed) > 0,
    }


def _find_module_contract(module_id: str) -> Dict[str, Any]:
    contract = load_contract(REPO_ROOT)
    for mod in contract.get("modules", []):
        module = mod.get("module", {})
        if module.get("id") == module_id:
            return module
    return {}


def _in_globs(path: str, patterns: List[str]) -> bool:
    return any(fnmatch.fnmatch(path, pat) for pat in patterns)


def resolve_task_context(*, module_id: str, task_scope_files: List[str], task_constraints: List[str], task_acceptance: List[str]) -> Dict[str, Any]:
    contract = load_contract(REPO_ROOT)
    system_intent = {"system": contract.get("system", {}).get("system", {}), "policy": contract.get("system", {}).get("policy", {})}
    module = _find_module_contract(module_id)
    module_intent = module.get("intent", {})
    task_intent = {"scopeFiles": task_scope_files, "constraints": task_constraints, "acceptanceCriteria": task_acceptance}
    merged_intent = deep_merge(deep_merge(system_intent, module_intent), task_intent)
    include_globs = module.get("context", {}).get("include_globs", []) or []
    exclude_globs = module.get("context", {}).get("exclude_globs", []) or []
    resolved_scope = []
    for path in task_scope_files:
        in_scope = True if not include_globs else _in_globs(path, include_globs)
        excluded = _in_globs(path, exclude_globs) if exclude_globs else False
        if in_scope and not excluded:
            resolved_scope.append(path)
    return {"moduleId": module_id, "resolvedScopeFiles": sorted(set(resolved_scope)), "mergedIntent": merged_intent}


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


def _read_json_artifact(name: str) -> Dict[str, Any]:
    path = ARTIFACT_MAP[name]
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def build_autonomy_context() -> Dict[str, Any]:
    return {
        "systemGraph": _read_json_artifact("system_graph"),
        "impactMap": _read_json_artifact("impact_map"),
        "taskDag": _read_json_artifact("task_dag"),
        "taskQueue": _read_json_artifact("task_queue"),
        "systemState": _read_json_artifact("system_state"),
        "validationReport": _read_json_artifact("validation_report"),
        "recentTaskRuns": read_jsonl(REPO_ROOT / "harness/state/TaskRuns.jsonl")[-20:],
    }

