from __future__ import annotations

from typing import Dict, List


def next_ready_tasks(nodes: List[Dict], edges: List[Dict], done_task_ids: List[str]) -> List[str]:
    deps: Dict[str, List[str]] = {n["taskId"]: [] for n in nodes}
    for edge in edges:
        deps.setdefault(edge["toTaskId"], []).append(edge["fromTaskId"])
    done = set(done_task_ids)
    ready = []
    for node in nodes:
        task_id = node["taskId"]
        if task_id in done:
            continue
        if all(dep in done for dep in deps.get(task_id, [])):
            ready.append(task_id)
    return ready

