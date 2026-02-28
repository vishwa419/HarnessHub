from __future__ import annotations

from typing import Dict


def build_dashboard_summary(system_state: Dict, task_queue: Dict, validation_report: Dict) -> Dict:
    return {
        "health": system_state.get("health", {}),
        "queue": task_queue.get("summary", {}),
        "overallPassed": bool(validation_report.get("overallPassed")),
        "nextTaskIds": list(task_queue.get("nextTaskIds", [])),
    }

