from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List
from urllib.error import URLError
from urllib.request import Request, urlopen


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def call_openai_json(*, api_key: str, model: str, system_prompt: str, user_prompt: str) -> Dict[str, Any]:
    payload = {
        "model": model,
        "input": [
            {"role": "system", "content": [{"type": "input_text", "text": system_prompt}]},
            {"role": "user", "content": [{"type": "input_text", "text": user_prompt}]},
        ],
        "text": {"format": {"type": "json_object"}},
    }
    req = Request(
        "https://api.openai.com/v1/responses",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    with urlopen(req, timeout=45) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    output_text = body.get("output_text")
    if output_text:
        return json.loads(output_text)
    for item in body.get("output", []):
        for content in item.get("content", []):
            if content.get("type") == "output_text":
                return json.loads(content.get("text", "{}"))
    raise ValueError("OpenAI response did not contain JSON text output")


def maybe_generate_task_hints_with_openai(
    *,
    system_cfg: Dict[str, Any],
    modules: List[Dict[str, Any]],
    impacted_module_ids: List[str],
    changed_files: List[str],
    use_openai: bool,
) -> Dict[str, Any]:
    if not use_openai:
        return {}
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        return {}
    model = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")
    module_map = {m["module"]["id"]: m["module"] for m in modules}
    payload = {
        "system": system_cfg.get("system", {}),
        "impactedModules": {
            mid: {
                "name": module_map.get(mid, {}).get("name"),
                "goals": module_map.get(mid, {}).get("intent", {}).get("goals", []),
                "invariants": module_map.get(mid, {}).get("intent", {}).get("invariants", []),
                "acceptanceDefaults": module_map.get(mid, {}).get("intent", {}).get("acceptance_defaults", []),
            }
            for mid in impacted_module_ids
        },
        "changedFiles": changed_files,
    }
    system_prompt = (
        "You generate concise task metadata for a dependency-aware engineering DAG. "
        "Return strict JSON object keyed by module ID. "
        "Each value must include: title (string), goal (string), acceptanceCriteria (array of strings). "
        "Do not include markdown."
    )
    user_prompt = json.dumps(payload, indent=2)
    try:
        return call_openai_json(api_key=api_key, model=model, system_prompt=system_prompt, user_prompt=user_prompt)
    except (URLError, ValueError, TimeoutError) as err:
        print(f"[warn] OpenAI task hint generation failed, using deterministic defaults: {err}")
        return {}


def telemetry_events(*, impacted_modules: List[Dict[str, Any]], task_dag: Dict[str, Any], commit_sha: str, harness_id: str) -> List[Dict[str, Any]]:
    ts = now_iso()
    events = [
        {"type": "graph_compiled", "harnessId": harness_id, "timestamp": ts, "refs": {"commitSha": commit_sha}},
        {"type": "commit_mapped", "harnessId": harness_id, "timestamp": ts, "refs": {"commitSha": commit_sha}},
        {"type": "dag_generated", "harnessId": harness_id, "timestamp": ts, "refs": {"commitSha": commit_sha}},
    ]
    for mod in impacted_modules:
        mid = mod.get("moduleId")
        if mid and mid != "module.unknown":
            events.append({"type": "intent_defined", "harnessId": harness_id, "timestamp": ts, "refs": {"moduleId": mid, "commitSha": commit_sha}})
    for task in task_dag.get("nodes", []):
        events.append(
            {
                "type": "task_started",
                "harnessId": harness_id,
                "timestamp": ts,
                "refs": {"taskId": task.get("taskId"), "moduleId": task.get("moduleId"), "commitSha": commit_sha},
            }
        )
    return events


def write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def write_jsonl(path: Path, rows: List[Dict[str, Any]], append: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = "".join(json.dumps(r) + "\n" for r in rows)
    if append and path.exists():
        with path.open("a", encoding="utf-8") as f:
            f.write(content)
        return
    path.write_text(content, encoding="utf-8")


def ensure_jsonl_exists(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text("", encoding="utf-8")

