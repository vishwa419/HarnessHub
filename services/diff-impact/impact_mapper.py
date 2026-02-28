from __future__ import annotations

from typing import Dict, List, Tuple


def _prefix(glob_path: str) -> str:
    for token in ("**", "*", "{"):
        idx = glob_path.find(token)
        if idx != -1:
            return glob_path[:idx].rstrip("/")
    return glob_path.rstrip("/")


def map_changed_files_to_modules(changed_files: List[str], module_registry: List[Dict[str, object]]) -> Tuple[List[Dict[str, object]], bool]:
    impacted: Dict[str, List[str]] = {}
    unknown: List[str] = []
    for path in changed_files:
        matched = False
        for module in module_registry:
            module_id = str(module.get("module_id"))
            for root in module.get("path_roots", []) or []:
                if path.startswith(_prefix(str(root))):
                    impacted.setdefault(module_id, []).append(path)
                    matched = True
                    break
            if matched:
                break
        if not matched:
            unknown.append(path)

    impacted_modules = [
        {"moduleId": module_id, "changedPaths": sorted(paths), "direct": True}
        for module_id, paths in sorted(impacted.items())
    ]
    if unknown:
        impacted_modules.append({"moduleId": "module.unknown", "changedPaths": sorted(unknown), "direct": True})
    direct_ids = [m["moduleId"] for m in impacted_modules if m["moduleId"] != "module.unknown"]
    return impacted_modules, len(direct_ids) > 1

