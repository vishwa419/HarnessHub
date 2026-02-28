from __future__ import annotations

import unittest

from projection import project_health


class StateProjectionTests(unittest.TestCase):
    def test_project_health_counts_queue_states(self) -> None:
        queue = [
            {"status": "Done"},
            {"status": "Done"},
            {"status": "Failed"},
            {"status": "Blocked"},
        ]
        health = project_health(queue, module_count=4)
        self.assertEqual(health["validatedPct"], 50.0)
        self.assertEqual(health["violatingCount"], 1)
        self.assertEqual(health["inProgressCount"], 1)


if __name__ == "__main__":
    unittest.main()

