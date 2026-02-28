from __future__ import annotations

import unittest

from context_loader import merge_intent_context


class IntentContextLoaderTests(unittest.TestCase):
    def test_precedence_system_module_task(self) -> None:
        system_intent = {"policy": {"mode": "strict", "level": 1}, "a": 1}
        module_intent = {"policy": {"level": 2}, "b": 2}
        task_intent = {"policy": {"mode": "task"}, "c": 3}
        merged = merge_intent_context(system_intent, module_intent, task_intent)
        self.assertEqual(merged["policy"]["mode"], "task")
        self.assertEqual(merged["policy"]["level"], 2)
        self.assertEqual(merged["a"], 1)
        self.assertEqual(merged["b"], 2)
        self.assertEqual(merged["c"], 3)

    def test_merge_is_deterministic(self) -> None:
        data = (
            {"policy": {"mode": "strict"}, "rules": {"x": 1}},
            {"policy": {"level": 2}, "rules": {"y": 2}},
            {"policy": {"mode": "task"}, "rules": {"z": 3}},
        )
        first = merge_intent_context(*data)
        second = merge_intent_context(*data)
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()

