from __future__ import annotations

from pathlib import Path
import unittest

from compiler import compile_system_graph


class SpecCompilerTests(unittest.TestCase):
    def test_compile_system_graph_is_deterministic(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        first = compile_system_graph(repo_root)
        second = compile_system_graph(repo_root)
        self.assertEqual(first["inputHash"], second["inputHash"])
        self.assertGreaterEqual(len(first.get("nodes", [])), 1)
        self.assertEqual(first.get("systemId"), "system.harnesshub")


if __name__ == "__main__":
    unittest.main()

