from __future__ import annotations

from pathlib import Path
from typing import Dict, List


ALLOWED_PREFIXES = ("harness/", "README.md")


def in_commit_gate_scope(changed_files: List[str]) -> bool:
    for path in changed_files:
        if not any(path == p or path.startswith(p) for p in ALLOWED_PREFIXES):
            return False
    return True


def build_commit_gate_payload(*, draft_id: str, changed_files: List[str], allow_commit: bool, summary: str) -> Dict[str, object]:
    return {
        "version": "1.0",
        "draftId": draft_id,
        "allowCommit": bool(allow_commit),
        "summary": summary,
        "reviewedFiles": changed_files,
    }


def write_commit_errors_log(log_path: Path, messages: List[str]) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as f:
        for msg in messages:
            f.write(msg.strip() + "\n")

