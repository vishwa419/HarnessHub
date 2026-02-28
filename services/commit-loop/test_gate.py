from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from gate import build_commit_gate_payload, in_commit_gate_scope, write_commit_errors_log


class CommitLoopGateTests(unittest.TestCase):
    def test_scope_allows_harness_and_readme_only(self) -> None:
        self.assertTrue(in_commit_gate_scope(["harness/system.yaml", "README.md"]))
        self.assertFalse(in_commit_gate_scope(["backend/app/main.py"]))

    def test_build_payload_has_required_fields(self) -> None:
        payload = build_commit_gate_payload(
            draft_id="d1",
            changed_files=["harness/rules.global.yaml"],
            allow_commit=False,
            summary="conflict detected",
        )
        self.assertIn("allowCommit", payload)
        self.assertEqual(payload["draftId"], "d1")

    def test_write_commit_errors_log_appends(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "commit-errors.log"
            write_commit_errors_log(log_path, ["error a", "error b"])
            text = log_path.read_text(encoding="utf-8")
            self.assertIn("error a", text)
            self.assertIn("error b", text)


if __name__ == "__main__":
    unittest.main()

