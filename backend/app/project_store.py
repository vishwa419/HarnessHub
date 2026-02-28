from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

import yaml

from .db import insert_project_snapshot, upsert_project


def _read_yaml(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    parsed = yaml.safe_load(path.read_text(encoding="utf-8"))
    return parsed if isinstance(parsed, dict) else {}


def _collect_harness_state(repo_root: Path) -> Dict[str, Any]:
    harness = repo_root / "harness"
    modules: Dict[str, Dict[str, Any]] = {}
    modules_root = harness / "modules"
    if modules_root.exists():
        for module_yaml in sorted(modules_root.glob("*/module.yaml")):
            modules[str(module_yaml.parent.name)] = _read_yaml(module_yaml)
    return {
        "project": _read_yaml(harness / "project.yaml"),
        "system": _read_yaml(harness / "system.yaml"),
        "rules": _read_yaml(harness / "rules.global.yaml"),
        "workflow": _read_yaml(harness / "workflows/execution.yaml"),
        "modules": modules,
    }


def persist_project_harness_snapshot(
    *,
    repo_root: Path,
    project_name: str,
    project_key: Optional[str] = None,
    source: str,
    actor_email: Optional[str],
    metadata: Dict[str, Any] | None = None,
) -> Dict[str, str]:
    harness_state = _collect_harness_state(repo_root)
    profile = harness_state.get("system", {}).get("projectProfile", {})
    effective_key = (project_key or str(project_name).strip().lower().replace(" ", "-")).strip()
    project_id = upsert_project(project_key=effective_key, name=project_name, current_profile=profile)
    snapshot_id = insert_project_snapshot(
        project_id=project_id,
        source=source,
        actor_email=actor_email,
        profile=profile,
        harness_state=harness_state,
        metadata=metadata or {},
    )
    return {"project_id": project_id, "snapshot_id": snapshot_id}

