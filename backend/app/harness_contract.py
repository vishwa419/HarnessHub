from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Tuple

import yaml

CANONICAL_FILES = {
    "system": "harness/system.yaml",
    "rules": "harness/rules.global.yaml",
    "workflow": "harness/workflows/execution.yaml",
}

LEGACY_ALIASES = {
    "system": "harness/architecture.yaml",
    "rules": "harness/rules.yaml",
    "intent": "harness/intent.yaml",
}


def _read_yaml(path: Path) -> Dict[str, Any]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return raw if isinstance(raw, dict) else {}


def resolve_contract_paths(repo_root: Path) -> Dict[str, Path]:
    resolved: Dict[str, Path] = {}
    for key, rel in CANONICAL_FILES.items():
        canonical = repo_root / rel
        if canonical.exists():
            resolved[key] = canonical
            continue
        legacy_rel = LEGACY_ALIASES.get(key)
        if legacy_rel:
            legacy = repo_root / legacy_rel
            if legacy.exists():
                resolved[key] = legacy
                continue
        resolved[key] = canonical
    return resolved


def load_contract(repo_root: Path) -> Dict[str, Any]:
    paths = resolve_contract_paths(repo_root)
    module_paths = sorted((repo_root / "harness/modules").glob("*/module.yaml"))
    intent_path = repo_root / LEGACY_ALIASES["intent"]

    modules = [_read_yaml(p) for p in module_paths if p.exists()]
    if not modules and intent_path.exists():
        # Legacy fallback keeps backward compatibility for older single-file intent.
        modules = [{"module": m} for m in _read_yaml(intent_path).get("modules", []) if isinstance(m, dict)]

    return {
        "paths": {
            "system": paths["system"],
            "rules": paths["rules"],
            "workflow": paths["workflow"],
            "intent": intent_path,
            "module_files": [p.resolve() for p in module_paths],
        },
        "system": _read_yaml(paths["system"]) if paths["system"].exists() else {},
        "rules": _read_yaml(paths["rules"]) if paths["rules"].exists() else {},
        "workflow": _read_yaml(paths["workflow"]) if paths["workflow"].exists() else {},
        "modules": modules,
    }


def contract_source_items(repo_root: Path) -> List[Tuple[str, str]]:
    contract = load_contract(repo_root)
    items: List[Tuple[str, str]] = []
    paths = contract["paths"]
    for key in ("system", "rules", "workflow"):
        p = paths[key]
        if p.exists():
            items.append((str(p.relative_to(repo_root)), p.read_text(encoding="utf-8")))
    for p in paths["module_files"]:
        if p.exists():
            items.append((str(p.relative_to(repo_root)), p.read_text(encoding="utf-8")))
    return items


def list_editable_intent_paths(repo_root: Path) -> List[str]:
    files = {"README.md"}
    harness_root = repo_root / "harness"
    for path in harness_root.glob("**/*.yaml"):
        files.add(str(path.resolve().relative_to(repo_root)))
    return sorted(files)

