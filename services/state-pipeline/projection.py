from __future__ import annotations

from typing import Dict, List


def project_health(queue_items: List[Dict], module_count: int) -> Dict[str, float]:
    done = sum(1 for item in queue_items if item.get("status") == "Done")
    failed = sum(1 for item in queue_items if item.get("status") == "Failed")
    running = sum(1 for item in queue_items if item.get("status") in ("Running", "Ready", "Blocked"))
    total = module_count or 1
    return {
        "validatedPct": round((done / total) * 100, 2),
        "violatingCount": failed,
        "inProgressCount": running,
    }

