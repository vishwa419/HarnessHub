from __future__ import annotations

import json
import socket
import time
from typing import Any, Dict, List
from urllib.error import URLError
from urllib.request import Request, urlopen

from .config import OPENAI_API_KEY, OPENAI_MODEL


class OpenAIConfigError(RuntimeError):
    pass


def _post_json(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not OPENAI_API_KEY:
        raise OpenAIConfigError("OPENAI_API_KEY is required for AI tasks.")
    req = Request(
        "https://api.openai.com/v1/responses",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {OPENAI_API_KEY}",
        },
        method="POST",
    )
    last_err: Exception | None = None
    for attempt in range(3):
        try:
            with urlopen(req, timeout=90) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (TimeoutError, URLError, socket.timeout) as err:
            last_err = err
            if attempt < 2:
                time.sleep(0.8 * (attempt + 1))
                continue
            break
    raise RuntimeError(f"OpenAI request failed after retries: {last_err}")


def _extract_output_text(body: Dict[str, Any]) -> str:
    output_text = body.get("output_text")
    if output_text:
        return output_text
    for item in body.get("output", []):
        for content in item.get("content", []):
            if content.get("type") == "output_text":
                return content.get("text", "")
    return ""


def generate_violation_explanation(data: Dict[str, Any]) -> str:
    payload = {
        "model": OPENAI_MODEL,
        "input": [
            {
                "role": "system",
                "content": [
                    {
                        "type": "input_text",
                        "text": "Explain rule violations for engineers in concise actionable bullet points.",
                    }
                ],
            },
            {"role": "user", "content": [{"type": "input_text", "text": json.dumps(data)}]},
        ],
    }
    body = _post_json(payload)
    return _extract_output_text(body).strip()


def generate_autonomy_actions(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    payload = {
        "model": OPENAI_MODEL,
        "input": [
            {
                "role": "system",
                "content": [
                    {
                        "type": "input_text",
                        "text": (
                            "You are HarnessHub planner. Return strict JSON object with key `actions`.\n"
                            "Each action item must include: id, title, module_id, priority, rationale, suggested_changed_files (array).\n"
                            "Priorities allowed: P0, P1, P2.\n"
                            "Use only module IDs that exist in input system graph."
                        ),
                    }
                ],
            },
            {"role": "user", "content": [{"type": "input_text", "text": json.dumps(data)}]},
        ],
        "text": {"format": {"type": "json_object"}},
    }
    body = _post_json(payload)
    text = _extract_output_text(body).strip()
    parsed = json.loads(text) if text else {}
    actions = parsed.get("actions", [])
    if not isinstance(actions, list):
        return []
    return [a for a in actions if isinstance(a, dict)]


def generate_executor_decision(data: Dict[str, Any]) -> Dict[str, Any]:
    payload = {
        "model": OPENAI_MODEL,
        "input": [
            {
                "role": "system",
                "content": [
                    {
                        "type": "input_text",
                        "text": (
                            "You are a deterministic task executor judge for HarnessHub.\n"
                            "Return strict JSON object with keys:\n"
                            "- passed (boolean)\n"
                            "- summary (string)\n"
                            "- violations (array of {rule_id,severity,message})\n"
                            "Severity values: error, warning, info.\n"
                            "Judge success by intent alignment across task, impact, queue, and validation context.\n"
                            "Missing scope file change evidence is advisory only and must not automatically fail the task."
                        ),
                    }
                ],
            },
            {"role": "user", "content": [{"type": "input_text", "text": json.dumps(data)}]},
        ],
        "text": {"format": {"type": "json_object"}},
    }
    body = _post_json(payload)
    text = _extract_output_text(body).strip()
    parsed = json.loads(text) if text else {}
    violations = parsed.get("violations", [])
    if not isinstance(violations, list):
        violations = []
    return {
        "passed": bool(parsed.get("passed", True)),
        "summary": str(parsed.get("summary", "No summary.")),
        "violations": [v for v in violations if isinstance(v, dict)],
    }


def review_commit_intent(data: Dict[str, Any]) -> Dict[str, Any]:
    payload = {
        "model": OPENAI_MODEL,
        "input": [
            {
                "role": "system",
                "content": [
                    {
                        "type": "input_text",
                        "text": (
                            "You are HarnessHub commit gate reviewer.\n"
                            "Review a proposed harness/README draft for intent conflicts.\n"
                            "You must evaluate intent drift using: filePath, baseContent, proposedContent, proposedDiff, and hierarchyContext.\n"
                            "Hierarchy context includes system/rules/workflow/modules and must be used to detect cross-file conflicts.\n"
                            "Block commit when the change weakens governance, removes required rule structure, or creates hierarchy contradictions.\n"
                            "Return strict JSON object with keys:\n"
                            "- allowCommit (boolean)\n"
                            "- summary (string)\n"
                            "- conflicts (array of strings)\n"
                            "- violations (array of {rule_id,severity,message})\n"
                            "Severity values: error, warning, info.\n"
                            "If any error-severity violation exists, allowCommit must be false."
                        ),
                    }
                ],
            },
            {"role": "user", "content": [{"type": "input_text", "text": json.dumps(data)}]},
        ],
        "text": {"format": {"type": "json_object"}},
    }
    body = _post_json(payload)
    text = _extract_output_text(body).strip()
    parsed = json.loads(text) if text else {}
    conflicts = parsed.get("conflicts", [])
    if not isinstance(conflicts, list):
        conflicts = []
    violations = parsed.get("violations", [])
    if not isinstance(violations, list):
        violations = []
    return {
        "allowCommit": bool(parsed.get("allowCommit", False)),
        "summary": str(parsed.get("summary", "No summary.")),
        "conflicts": [str(c) for c in conflicts],
        "violations": [v for v in violations if isinstance(v, dict)],
    }


def generate_project_module_plan(data: Dict[str, Any]) -> Dict[str, Any]:
    payload = {
        "model": OPENAI_MODEL,
        "input": [
            {
                "role": "system",
                "content": [
                    {
                        "type": "input_text",
                        "text": (
                            "You design a HarnessHub module plan from a product description. "
                            "Return strict JSON object with key modules (array). "
                            "Each module item must include: id, name, path_roots (array), depends_on (array), "
                            "goals (array), invariants (array), acceptance_defaults (array). "
                            "Module id must start with module."
                        ),
                    }
                ],
            },
            {"role": "user", "content": [{"type": "input_text", "text": json.dumps(data)}]},
        ],
        "text": {"format": {"type": "json_object"}},
    }
    body = _post_json(payload)
    text = _extract_output_text(body).strip()
    parsed = json.loads(text) if text else {}
    modules = parsed.get("modules", [])
    if not isinstance(modules, list):
        modules = []
    return {"modules": [m for m in modules if isinstance(m, dict)]}


def generate_project_yaml_file(data: Dict[str, Any]) -> str:
    payload = {
        "model": OPENAI_MODEL,
        "input": [
            {
                "role": "system",
                "content": [
                    {
                        "type": "input_text",
                        "text": (
                            "Return only valid YAML. No markdown fences. "
                            "Preserve required HarnessHub fields from the existing scaffold unless explicitly replaced."
                        ),
                    }
                ],
            },
            {"role": "user", "content": [{"type": "input_text", "text": json.dumps(data)}]},
        ],
    }
    body = _post_json(payload)
    return _extract_output_text(body).strip()


def generate_project_wizard_proposal(data: Dict[str, Any]) -> Dict[str, Any]:
    payload = {
        "model": OPENAI_MODEL,
        "input": [
            {
                "role": "system",
                "content": [
                    {
                        "type": "input_text",
                        "text": (
                            "You are a software architect. Return strict JSON object with keys: "
                            "proposed_modules (array of strings), proposed_folder_structure (array of paths), rationale (string). "
                            "Folder structure should reflect requested tech stack, modules, rules, and limits."
                        ),
                    }
                ],
            },
            {"role": "user", "content": [{"type": "input_text", "text": json.dumps(data)}]},
        ],
        "text": {"format": {"type": "json_object"}},
    }
    body = _post_json(payload)
    text = _extract_output_text(body).strip()
    parsed = json.loads(text) if text else {}
    modules = parsed.get("proposed_modules", [])
    folders = parsed.get("proposed_folder_structure", [])
    return {
        "proposed_modules": [str(x) for x in modules if isinstance(x, str)],
        "proposed_folder_structure": [str(x) for x in folders if isinstance(x, str)],
        "rationale": str(parsed.get("rationale", "")),
    }
