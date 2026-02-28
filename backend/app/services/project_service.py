from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import yaml
from ..openai_client import (
    generate_project_module_plan,
    generate_project_wizard_proposal,
    generate_project_yaml_file,
)


def _read_yaml(path: Path) -> Dict[str, Any]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
    return raw if isinstance(raw, dict) else {}


def _slugify(name: str) -> str:
    base = re.sub(r"[^a-zA-Z0-9]+", "-", str(name or "").strip().lower()).strip("-")
    return base or "project"


def _unique_project_root(repo_root: Path, name: str) -> tuple[str, Path]:
    projects_root = repo_root / "projects"
    projects_root.mkdir(parents=True, exist_ok=True)
    base_slug = _slugify(name)
    candidate_slug = base_slug
    candidate_root = projects_root / candidate_slug
    i = 2
    while candidate_root.exists():
        candidate_slug = f"{base_slug}-{i}"
        candidate_root = projects_root / candidate_slug
        i += 1
    return candidate_slug, candidate_root


def _write_yaml(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def _ensure_seed_files(project_root: Path, template_root: Path) -> None:
    harness = project_root / "harness"
    harness.mkdir(parents=True, exist_ok=True)
    seed_map = {
        "system.yaml": {
            "version": "1.0",
            "systemId": "system.default",
            "projectProfile": {},
            "moduleRegistry": [],
        },
        "rules.global.yaml": {"version": "1.0", "rules": []},
        "workflows/execution.yaml": {"version": "1.0", "workflows": {}},
    }
    for rel, fallback in seed_map.items():
        target = harness / rel
        src = template_root / rel
        if target.exists():
            continue
        if src.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
        else:
            _write_yaml(target, fallback)


def bootstrap_project(
    *,
    repo_root: Path,
    name: str,
    backend: str,
    frontend: str,
    package_manager_backend: str,
    package_manager_frontend: str,
) -> Dict[str, Any]:
    project_key, project_root = _unique_project_root(repo_root, name)
    harness = project_root / "harness"
    _ensure_seed_files(project_root, repo_root / "harness")
    project_path = harness / "project.yaml"
    system_path = harness / "system.yaml"

    project_doc = {
        "version": "1.0",
        "project": {
            "name": name,
            "runtime": {"backend": backend, "frontend": frontend},
            "package_managers": {
                "backend": package_manager_backend,
                "frontend": package_manager_frontend,
            },
            "repo": {
                "key": project_key,
                "path": str(project_root.relative_to(repo_root)),
                "created_at": datetime.now(timezone.utc).isoformat(),
            },
        },
    }
    _write_yaml(project_path, project_doc)

    system = _read_yaml(system_path)
    system.setdefault("projectProfile", {})
    system["projectProfile"]["runtime"] = {"backend": backend, "frontend": frontend}
    system["projectProfile"]["package_managers"] = {
        "backend": package_manager_backend,
        "frontend": package_manager_frontend,
    }
    system.setdefault("hygienePolicy", {"enabled": True, "block_on": ["error"], "rules": []})
    _write_yaml(system_path, system)

    return {
        "project_path": str(project_path.relative_to(repo_root)),
        "system_path": str(system_path.relative_to(repo_root)),
        "repo_path": str(project_root.relative_to(repo_root)),
        "project_key": project_key,
        "name": name,
        "project_profile": system.get("projectProfile", {}),
    }


def _safe_yaml_doc(text: str) -> Dict[str, Any]:
    parsed = yaml.safe_load(text)
    if not isinstance(parsed, dict):
        raise ValueError("Generated YAML must parse to object")
    return parsed


def bootstrap_project_from_prompt(
    *,
    repo_root: Path,
    name: str,
    description: str,
    backend: str,
    frontend: str,
    package_manager_backend: str,
    package_manager_frontend: str,
) -> Dict[str, Any]:
    base = bootstrap_project(
        repo_root=repo_root,
        name=name,
        backend=backend,
        frontend=frontend,
        package_manager_backend=package_manager_backend,
        package_manager_frontend=package_manager_frontend,
    )
    project_root = repo_root / str(base["repo_path"])
    harness = project_root / "harness"
    system_path = harness / "system.yaml"
    rules_path = harness / "rules.global.yaml"

    system_text = system_path.read_text(encoding="utf-8")
    rules_text = rules_path.read_text(encoding="utf-8")

    plan = generate_project_module_plan(
        {
            "projectName": name,
            "description": description,
            "existingSystemYaml": system_text,
            "existingRulesYaml": rules_text,
        }
    )
    modules: List[Dict[str, Any]] = plan.get("modules", [])

    generated_files: List[str] = []

    next_system = generate_project_yaml_file(
        {
            "targetFile": "harness/system.yaml",
            "task": "Update system-level topology, module_registry, dependency edges, workflow order and project profile from description.",
            "projectName": name,
            "description": description,
            "modulePlan": modules,
            "existingYaml": system_text,
        }
    )
    _safe_yaml_doc(next_system)
    system_path.write_text(next_system.strip() + "\n", encoding="utf-8")
    generated_files.append("harness/system.yaml")

    next_rules = generate_project_yaml_file(
        {
            "targetFile": "harness/rules.global.yaml",
            "task": "Update governance, quality, and task rules for this project while preserving HarnessHub rule structure.",
            "projectName": name,
            "description": description,
            "modulePlan": modules,
            "existingYaml": rules_text,
        }
    )
    _safe_yaml_doc(next_rules)
    rules_path.write_text(next_rules.strip() + "\n", encoding="utf-8")
    generated_files.append("harness/rules.global.yaml")

    for mod in modules:
        module_id = str(mod.get("id", "")).strip()
        if not module_id.startswith("module."):
            continue
        slug = module_id.replace("module.", "").strip() or "module"
        module_dir = harness / "modules" / slug
        module_dir.mkdir(parents=True, exist_ok=True)
        module_path = module_dir / "module.yaml"
        existing = module_path.read_text(encoding="utf-8") if module_path.exists() else "version: '1.0'\nmodule: {}\n"
        module_yaml = generate_project_yaml_file(
            {
                "targetFile": f"harness/modules/{slug}/module.yaml",
                "task": "Generate module-level intent YAML for this module only.",
                "projectName": name,
                "description": description,
                "moduleSpec": mod,
                "existingYaml": existing,
            }
        )
        _safe_yaml_doc(module_yaml)
        module_path.write_text(module_yaml.strip() + "\n", encoding="utf-8")
        generated_files.append(str(module_path.relative_to(repo_root)))

    return {
        **base,
        "generated_files": generated_files,
        "module_count": len([m for m in modules if str(m.get("id", "")).startswith("module.")]),
        "project_profile": _read_yaml(system_path).get("projectProfile", {}),
    }


def propose_project_from_wizard(data: Dict[str, Any]) -> Dict[str, Any]:
    description = str(data.get("description", "")).strip()
    if not description:
        raise ValueError("description is required")
    modules = [m.strip() for m in data.get("modules", []) if isinstance(m, str) and m.strip()]
    stack = str(data.get("tech_stack", "")).strip()
    proposal = generate_project_wizard_proposal(
        {
            "name": data.get("name"),
            "projectStructure": data.get("project_structure"),
            "requestedModules": modules,
            "techStack": stack,
            "description": description,
            "rules": data.get("rules", ""),
            "lineLimit": data.get("line_limit", 500),
            "functionLengthLimit": data.get("function_length_limit", 80),
            "lintRules": data.get("lint_rules", ""),
            "moduleSplitRules": data.get("module_split_rules", ""),
        }
    )
    if not proposal.get("proposed_folder_structure"):
        # Deterministic fallback structure.
        proposal["proposed_folder_structure"] = [
            "README.md",
            "backend/app/main.py",
            "apps/web/src/main.js",
            "harness/system.yaml",
            "harness/rules.global.yaml",
            "harness/workflows/execution.yaml",
        ] + [f"harness/modules/{m.replace(' ', '-')}/module.yaml" for m in (modules or ["core"])]
    if not proposal.get("proposed_modules"):
        proposal["proposed_modules"] = modules or ["core"]
    return proposal

