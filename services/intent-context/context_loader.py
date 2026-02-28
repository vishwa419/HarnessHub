from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    out = deepcopy(base)
    for key, value in override.items():
        if key in out and isinstance(out[key], dict) and isinstance(value, dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = deepcopy(value)
    return out


def merge_intent_context(system_intent: Dict[str, Any], module_intent: Dict[str, Any], task_intent: Dict[str, Any]) -> Dict[str, Any]:
    """
    Deterministic precedence:
    system -> module -> task
    """
    merged = _deep_merge(system_intent, module_intent)
    merged = _deep_merge(merged, task_intent)
    return merged

