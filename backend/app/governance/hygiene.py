from __future__ import annotations

import shlex
import subprocess
from pathlib import Path
from typing import Any, Dict, List


def _iter_hygiene_commands(project_profile: Dict[str, Any]) -> List[Dict[str, Any]]:
    hygiene = project_profile.get("hygiene_commands", {})
    out: List[Dict[str, Any]] = []
    for category in ("lint", "tests", "typecheck", "security"):
        for item in hygiene.get(category, []) or []:
            if isinstance(item, dict) and item.get("command"):
                out.append(
                    {
                        "category": category,
                        "command": str(item.get("command", "")),
                        "severity": str(item.get("severity", "error")),
                    }
                )
    return out


def evaluate_hygiene_policy(
    *,
    repo_root: Path,
    system_cfg: Dict[str, Any],
    rules_cfg: Dict[str, Any],
) -> List[Dict[str, Any]]:
    policy = system_cfg.get("hygienePolicy", {})
    if not bool(policy.get("enabled", False)):
        return []

    active_rules = set(policy.get("rules", []))
    project_profile = system_cfg.get("projectProfile", {})
    commands = _iter_hygiene_commands(project_profile)
    if not commands:
        return []

    rule_by_category = {
        "lint": "quality.lint-required-on-task",
        "tests": "quality.tests-required-on-task",
        "typecheck": "quality.typecheck-required-on-task",
        "security": "quality.security-required-on-task",
    }
    declared_rules = {r.get("rule_id"): r for r in rules_cfg.get("rules", [])}

    violations: List[Dict[str, Any]] = []
    for item in commands:
        rule_id = rule_by_category.get(item["category"])
        if rule_id and active_rules and rule_id not in active_rules:
            continue
        cmd = item["command"]
        try:
            proc = subprocess.run(
                shlex.split(cmd),
                cwd=str(repo_root),
                capture_output=True,
                text=True,
                check=False,
            )
        except Exception as err:
            violations.append(
                {
                    "rule_id": rule_id or "quality.hygiene-command",
                    "severity": item["severity"],
                    "message": f"Hygiene command failed to execute: {cmd} ({err})",
                }
            )
            continue
        if proc.returncode != 0:
            rule_meta = declared_rules.get(rule_id or "", {})
            violations.append(
                {
                    "rule_id": rule_id or "quality.hygiene-command",
                    "severity": str(rule_meta.get("severity", item["severity"])),
                    "message": (
                        f"{item['category']} check failed: {cmd}. "
                        f"stderr: {(proc.stderr or '').strip()[:300]}"
                    ),
                }
            )
    return violations

