from __future__ import annotations

import unittest

from read_model import build_dashboard_summary


class DashboardReadModelTests(unittest.TestCase):
    def test_summary_pulls_only_read_artifacts(self) -> None:
        state = {"health": {"validatedPct": 75.0}}
        queue = {"summary": {"ready": 1}, "nextTaskIds": ["task.x"]}
        validation = {"overallPassed": False}
        summary = build_dashboard_summary(state, queue, validation)
        self.assertEqual(summary["health"]["validatedPct"], 75.0)
        self.assertEqual(summary["queue"]["ready"], 1)
        self.assertFalse(summary["overallPassed"])
        self.assertEqual(summary["nextTaskIds"], ["task.x"])


if __name__ == "__main__":
    unittest.main()

