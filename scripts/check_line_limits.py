#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path

MAX_LINES = 500
ROOT = Path(__file__).resolve().parents[1]
EXTENSIONS = {".py", ".js", ".ts", ".tsx"}
EXCLUDE_PARTS = {"node_modules", "dist", ".git", ".venv"}
EXCLUDE_PREFIXES = ("harness/state/", "harness/generated/")


def is_source_file(path: Path) -> bool:
    if path.suffix not in EXTENSIONS:
        return False
    rel = str(path.relative_to(ROOT))
    if any(part in EXCLUDE_PARTS for part in path.parts):
        return False
    if rel.startswith(EXCLUDE_PREFIXES):
        return False
    return True


def main() -> int:
    violations: list[tuple[int, str]] = []
    for path in ROOT.rglob("*"):
        if not path.is_file() or not is_source_file(path):
            continue
        with path.open("r", encoding="utf-8", errors="ignore") as f:
            line_count = sum(1 for _ in f)
        if line_count > MAX_LINES:
            violations.append((line_count, str(path.relative_to(ROOT))))
    if violations:
        print(f"Line limit check failed (> {MAX_LINES} lines):")
        for count, rel in sorted(violations, reverse=True):
            print(f"{count:5d} {rel}")
        return 1
    print(f"Line limit check passed (max {MAX_LINES} lines).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

