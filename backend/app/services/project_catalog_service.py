from __future__ import annotations

import json
from typing import Any, Dict, List
from urllib.parse import quote_plus
from urllib.request import Request, urlopen

from ..db import list_project_snapshots, list_projects


def get_projects(limit: int = 50) -> List[Dict[str, Any]]:
    return list_projects(limit=limit)


def get_project_snapshots(project_id: str, limit: int = 50) -> List[Dict[str, Any]]:
    return list_project_snapshots(project_id=project_id, limit=limit)


def search_github_repos(query: str, limit: int = 10) -> List[Dict[str, Any]]:
    q = (query or "").strip() or "developer tools"
    per_page = max(1, min(limit, 20))
    url = (
        "https://api.github.com/search/repositories"
        f"?q={quote_plus(q)}&sort=stars&order=desc&per_page={per_page}"
    )
    req = Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "HarnessHub-Explorer",
        },
        method="GET",
    )
    with urlopen(req, timeout=20) as resp:
        payload = json.loads(resp.read().decode("utf-8") or "{}")
    items = payload.get("items", [])
    out: List[Dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        out.append(
            {
                "full_name": str(item.get("full_name", "")),
                "html_url": str(item.get("html_url", "")),
                "description": item.get("description"),
                "stars": int(item.get("stargazers_count", 0)),
                "language": item.get("language"),
            }
        )
    return out

