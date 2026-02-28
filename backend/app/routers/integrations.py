from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any, Dict, Optional

from fastapi import APIRouter, Header, HTTPException, Request

from ..config import GITHUB_WEBHOOK_SECRET
from ..harness_runtime import append_flow_event
from ..openai_client import OpenAIConfigError
from ..services.execution_service import run_autonomy_cycle

router = APIRouter()


@router.post("/api/integrations/github/webhook")
async def github_webhook(request: Request, x_hub_signature_256: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    body = await request.body()
    if GITHUB_WEBHOOK_SECRET:
        if not x_hub_signature_256:
            raise HTTPException(status_code=401, detail="Missing GitHub signature header")
        expected = "sha256=" + hmac.new(GITHUB_WEBHOOK_SECRET.encode("utf-8"), body, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, x_hub_signature_256):
            raise HTTPException(status_code=401, detail="Invalid GitHub signature")

    payload = json.loads(body.decode("utf-8") or "{}")
    commits = payload.get("commits", [])
    changed_files: list[str] = []
    for commit in commits:
        for key in ("added", "modified", "removed"):
            changed_files.extend(commit.get(key, []))
    changed_files = sorted(set(changed_files))
    commit_sha = payload.get("after") or payload.get("head_commit", {}).get("id") or "webhook"
    try:
        result = run_autonomy_cycle(commit_sha, changed_files)
        append_flow_event(
            {
                "type": "github_webhook_processed",
                "refs": {"commitSha": commit_sha, "repo": payload.get("repository", {}).get("full_name", "unknown")},
                "meta": {
                    "changed_files_count": len(changed_files),
                    "action_count": result["action_count"],
                    "overall_passed": result["overall_passed"],
                },
            }
        )
    except OpenAIConfigError as err:
        raise HTTPException(status_code=500, detail=str(err)) from err
    except Exception as err:
        raise HTTPException(status_code=500, detail=f"Webhook processing failed: {err}") from err
    return {"ok": True, **result, "changed_files_count": len(changed_files)}

