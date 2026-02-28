from __future__ import annotations

import unittest

from impact_mapper import map_changed_files_to_modules


class DiffImpactTests(unittest.TestCase):
    def test_maps_changed_files_and_flags_cross_module(self) -> None:
        registry = [
            {"module_id": "module.auth", "path_roots": ["services/auth/**"]},
            {"module_id": "module.specCompiler", "path_roots": ["services/spec-compiler/**"]},
        ]
        impacted, cross = map_changed_files_to_modules(
            ["services/auth/login.py", "services/spec-compiler/compiler.py"], registry
        )
        self.assertTrue(cross)
        ids = [m["moduleId"] for m in impacted]
        self.assertIn("module.auth", ids)
        self.assertIn("module.specCompiler", ids)

    def test_unmapped_files_go_to_unknown_bucket(self) -> None:
        registry = [{"module_id": "module.auth", "path_roots": ["services/auth/**"]}]
        impacted, cross = map_changed_files_to_modules(["README.md"], registry)
        self.assertFalse(cross)
        self.assertEqual(impacted[0]["moduleId"], "module.unknown")


if __name__ == "__main__":
    unittest.main()

