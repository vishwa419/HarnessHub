#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
from typing import Any, Dict, Optional
from urllib.request import Request, urlopen


def _backend_url(args: argparse.Namespace) -> str:
    return (args.backend_url or os.getenv("HH_BACKEND_URL") or "http://localhost:8000").rstrip("/")


def _token(args: argparse.Namespace) -> Optional[str]:
    return args.token or os.getenv("HH_TOKEN")


def _project_id(args: argparse.Namespace) -> str:
    project_id = (args.project_id or os.getenv("HH_PROJECT_ID") or "").strip()
    if not project_id:
        raise ValueError("project id is required (--project-id or HH_PROJECT_ID)")
    return project_id


def _request(
    method: str,
    url: str,
    payload: Optional[Dict[str, Any]],
    token: Optional[str],
) -> Dict[str, Any]:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = Request(
        url,
        data=(json.dumps(payload).encode("utf-8") if payload is not None else None),
        headers=headers,
        method=method,
    )
    with urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8") or "{}")


def cmd_status(args: argparse.Namespace) -> int:
    url = f"{_backend_url(args)}/api/projects/{_project_id(args)}/status"
    data = _request("GET", url, None, _token(args))
    print(json.dumps(data, indent=2))
    return 0


def cmd_generate(args: argparse.Namespace) -> int:
    payload = {"commit_sha": args.commit_sha, "changed_files": args.changed_files}
    data = _request("POST", f"{_backend_url(args)}/api/projects/{_project_id(args)}/generate", payload, _token(args))
    print(json.dumps(data, indent=2))
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    data = _request("POST", f"{_backend_url(args)}/api/projects/{_project_id(args)}/validations/run", {}, _token(args))
    print(json.dumps(data, indent=2))
    return 0


def cmd_queue(args: argparse.Namespace) -> int:
    data = _request("GET", f"{_backend_url(args)}/api/projects/{_project_id(args)}/task-queue", None, _token(args))
    print(json.dumps(data, indent=2))
    return 0


def cmd_tick(args: argparse.Namespace) -> int:
    payload = {"commit_sha": args.commit_sha, "changed_files": args.changed_files}
    data = _request("POST", f"{_backend_url(args)}/api/projects/{_project_id(args)}/autonomy/tick", payload, _token(args))
    print(json.dumps(data, indent=2))
    return 0


def cmd_executor_once(args: argparse.Namespace) -> int:
    payload = {"module_id": args.module_id}
    data = _request("POST", f"{_backend_url(args)}/api/projects/{_project_id(args)}/executor/run-once", payload, _token(args))
    print(json.dumps(data, indent=2))
    return 0


def cmd_executor_loop(args: argparse.Namespace) -> int:
    payload = {"max_steps": args.max_steps, "module_id": args.module_id, "stop_on_failure": args.stop_on_failure}
    data = _request("POST", f"{_backend_url(args)}/api/projects/{_project_id(args)}/executor/run-loop", payload, _token(args))
    print(json.dumps(data, indent=2))
    return 0


def cmd_sync(args: argparse.Namespace) -> int:
    for fn in (cmd_generate, cmd_validate, cmd_queue):
        code = fn(args)
        if code != 0:
            return code
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="HarnessHub thin CLI")
    p.add_argument("--backend-url", default=None, help="Control plane URL (default: HH_BACKEND_URL or http://localhost:8000)")
    p.add_argument("--token", default=None, help="Bearer token (default: HH_TOKEN)")
    p.add_argument("--project-id", default=None, help="Project ID (default: HH_PROJECT_ID)")

    sub = p.add_subparsers(dest="command", required=True)

    sp = sub.add_parser("status")
    sp.set_defaults(func=cmd_status)

    sp = sub.add_parser("generate")
    sp.add_argument("--commit-sha", default="hh-generate")
    sp.add_argument("--changed-files", nargs="*", default=[])
    sp.set_defaults(func=cmd_generate)

    sp = sub.add_parser("validate")
    sp.set_defaults(func=cmd_validate)

    sp = sub.add_parser("queue")
    sp.set_defaults(func=cmd_queue)

    sp = sub.add_parser("tick")
    sp.add_argument("--commit-sha", default="hh-tick")
    sp.add_argument("--changed-files", nargs="*", default=[])
    sp.set_defaults(func=cmd_tick)

    ex = sub.add_parser("executor")
    ex_sub = ex.add_subparsers(dest="executor_command", required=True)
    sp = ex_sub.add_parser("once")
    sp.add_argument("--module-id", default=None)
    sp.set_defaults(func=cmd_executor_once)
    sp = ex_sub.add_parser("loop")
    sp.add_argument("--max-steps", type=int, default=3)
    sp.add_argument("--module-id", default=None)
    sp.add_argument("--stop-on-failure", action="store_true", default=True)
    sp.set_defaults(func=cmd_executor_loop)

    sp = sub.add_parser("sync")
    sp.add_argument("--commit-sha", default="hh-sync")
    sp.add_argument("--changed-files", nargs="*", default=[])
    sp.set_defaults(func=cmd_sync)
    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return int(args.func(args))
    except ValueError as err:
        print(json.dumps({"ok": False, "error": str(err)}, indent=2))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

