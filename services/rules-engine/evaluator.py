from __future__ import annotations

from typing import Any, Dict, List, Set


def _subset_scope(changed_files: List[str], scope_files: List[str]) -> bool:
    scope: Set[str] = set(scope_files or [])
    return all(path in scope for path in changed_files)


def _allowed_commit_gate_paths(changed_files: List[str]) -> bool:
    allowed_prefixes = ("harness/", "README.md")
    return all(any(path == p or path.startswith(p) for p in allowed_prefixes) for path in changed_files)


def evaluate_policy_rules(rules_cfg: Dict[str, Any], context: Dict[str, Any]) -> List[Dict[str, Any]]:
    derived: List[Dict[str, Any]] = []
    for rule in rules_cfg.get("rules", []):
        if not rule.get("enabled", True):
            continue
        matcher = rule.get("matcher", {})
        mtype = matcher.get("type")
        command = matcher.get("command")
        rule_id = str(rule.get("rule_id", "unknown.rule"))
        severity = str(rule.get("severity", "error"))
        title = str(rule.get("title", rule_id))
        violated = False

        if mtype == "file-path" and rule_id == "scope.edits-within-task-context":
            violated = bool(context.get("changed_files")) and not _subset_scope(
                context.get("changed_files", []),
                context.get("task_scope_files", []),
            )
        elif mtype == "command" and command == "governance.commit_gate_scope_harness_and_readme_only":
            violated = bool(context.get("changed_files")) and not _allowed_commit_gate_paths(
                context.get("changed_files", [])
            )
        elif mtype == "command" and command == "governance.blocked_no_harness_task":
            summary = (context.get("task_queue") or {}).get("summary", {})
            violated = int(summary.get("ready", 0)) == 0 and int(summary.get("running", 0)) == 0

        if violated:
            derived.append({"rule_id": rule_id, "severity": severity, "message": f"{title} (policy check failed)."})
    return derived


def evaluate_violations(
    violations: List[Dict[str, Any]],
    block_on: List[str],
    rules_cfg: Dict[str, Any] | None = None,
    context: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    merged = list(violations)
    if rules_cfg:
        merged.extend(evaluate_policy_rules(rules_cfg, context or {}))
    severities = set(block_on or ["error"])
    blocked = any(v.get("severity") in severities for v in merged)
    return {"status": "FailedValidation" if blocked else "Passed", "blocked": blocked, "violations": merged}

