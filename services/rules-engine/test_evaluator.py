from __future__ import annotations

import unittest

from evaluator import evaluate_violations


class RulesEngineTests(unittest.TestCase):
    def test_error_blocks_completion(self) -> None:
        verdict = evaluate_violations([{"severity": "error"}], ["error"])
        self.assertTrue(verdict["blocked"])
        self.assertEqual(verdict["status"], "FailedValidation")

    def test_warning_does_not_block_when_policy_error_only(self) -> None:
        verdict = evaluate_violations([{"severity": "warning"}], ["error"])
        self.assertFalse(verdict["blocked"])
        self.assertEqual(verdict["status"], "Passed")


if __name__ == "__main__":
    unittest.main()

