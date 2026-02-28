from __future__ import annotations

import unittest

from scheduler import next_ready_tasks


class TaskDagSchedulerTests(unittest.TestCase):
    def test_dependency_satisfied_tasks_become_ready(self) -> None:
        nodes = [{"taskId": "a"}, {"taskId": "b"}, {"taskId": "c"}]
        edges = [{"fromTaskId": "a", "toTaskId": "b"}, {"fromTaskId": "b", "toTaskId": "c"}]
        self.assertEqual(next_ready_tasks(nodes, edges, []), ["a"])
        self.assertEqual(next_ready_tasks(nodes, edges, ["a"]), ["b"])


if __name__ == "__main__":
    unittest.main()

