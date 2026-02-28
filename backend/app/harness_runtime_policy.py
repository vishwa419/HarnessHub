from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Set

from .governance import evaluate_hygiene_policy
from .harness_contract import load_contract

REPO_ROOT = Path(__file__).resolve().parents[2]


def _allowed_commit_gate_paths(changed_files: List[str]) -> bool:
    allowed_prefixes = ("harness/", "README.md")
    return all(any(path == p or path.startswith(p) for p in allowed_prefixes) for path in changed_files)


def _subset_scope(changed_files: List[str], scope_files: List[str]) -> bool:
    scope_set: Set[str] = set(scope_files or [])
    return all(path in scope_set for path in changed_files)


def _allowed_module_edges(task_dag: Dict[str, Any], allowed_edges: List[Dict[str, Any]]) -> bool:
    module_by_task: Dict[str, str] = {n.get("taskId"): n.get("moduleId") for n in task_dag.get("nodes", []) if n.get("taskId")}
    allowed = {(e.get("from"), e.get("to")) for e in allowed_edges}
    for edge in task_dag.get("edges", []):
        src = module_by_task.get(edge.get("fromTaskId"))
        dst = module_by_task.get(edge.get("toTaskId"))
        if src and dst and (src, dst) not in allowed:
            return False
    return True


def _evaluate_policy_violations(*, rules_cfg: Dict[str, Any], context: Dict[str, Any]) -> List[Dict[str, Any]]:
    derived: List[Dict[str, Any]] = []
    rules = rules_cfg.get("rules", [])
    for rule in rules:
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
            changed = context.get("changed_files", []) or []
            scope = context.get("task_scope_files", []) or []
            violated = bool(changed) and not _subset_scope(changed, scope)
        elif mtype == "dependency-edge" and rule_id == "arch.allowed-module-edges":
            task_dag = context.get("task_dag", {}) or {}
            system_graph = context.get("system_graph", {}) or {}
            violated = not _allowed_module_edges(task_dag, system_graph.get("edges", []))
        elif mtype == "command" and command == "governance.commit_gate_scope_harness_and_readme_only":
            changed = context.get("changed_files", []) or []
            violated = bool(changed) and not _allowed_commit_gate_paths(changed)
        elif mtype == "command" and command == "governance.blocked_no_harness_task":
            queue = context.get("task_queue", {}) or {}
            summary = queue.get("summary", {})
            ready = int(summary.get("ready", 0))
            running = int(summary.get("running", 0))
            violated = ready == 0 and running == 0
        elif mtype == "command" and command == "execution.auto_claim_next_ready_by_dag_order":
            queue = context.get("task_queue", {}) or {}
            auto_claimed = context.get("auto_claimed_task_id")
            items = [i for i in queue.get("items", []) if i.get("status") == "Ready"]
            ordered = sorted(items, key=lambda x: x.get("dagIndex", 0))
            expected = ordered[0]["taskId"] if ordered else None
            if auto_claimed and expected:
                violated = auto_claimed != expected
        if violated:
            derived.append({"rule_id": rule_id, "severity": severity, "message": f"{title} (policy check failed)."})
    return derived


def evaluate_task_completion(violations: List[Dict[str, Any]], rule_context: Dict[str, Any] | None = None) -> Dict[str, Any]:
    contract = load_contract(REPO_ROOT)
    rules_cfg = contract.get("rules", {})
    system_cfg = contract.get("system", {})
    policy_violations = _evaluate_policy_violations(rules_cfg=rules_cfg, context=rule_context or {})
    hygiene_violations: List[Dict[str, Any]] = []
    if not rule_context or rule_context.get("run_hygiene", True):
        hygiene_violations = evaluate_hygiene_policy(repo_root=REPO_ROOT, system_cfg=system_cfg, rules_cfg=rules_cfg)
    merged_violations = [*violations, *policy_violations, *hygiene_violations]
    block_on = set(rules_cfg.get("policy", {}).get("block_on", ["error"]))
    blocked = any(v.get("severity") in block_on for v in merged_violations)
    status = "FailedValidation" if blocked else "Passed"
    return {"status": status, "blocked": blocked, "violations": merged_violations}

