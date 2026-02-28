from __future__ import annotations

import base64
import json
from typing import Any, Dict, List
from urllib.parse import quote
from urllib.request import Request, urlopen


def _gh_get(url: str) -> Dict[str, Any]:
    req = Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "HarnessHub-GitHub-Browser",
        },
        method="GET",
    )
    with urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8") or "{}")


def list_github_repo_path(repo: str, path: str = "") -> List[Dict[str, Any]]:
    clean_repo = repo.strip()
    clean_path = path.strip().strip("/")
    if not clean_repo or "/" not in clean_repo:
        raise ValueError("repo must be in owner/name format")
    url = f"https://api.github.com/repos/{quote(clean_repo)}/contents"
    if clean_path:
        url += f"/{quote(clean_path)}"
    payload = _gh_get(url)
    items = payload if isinstance(payload, list) else [payload]
    out: List[Dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        out.append(
            {
                "name": item.get("name"),
                "path": item.get("path"),
                "type": item.get("type"),  # file/dir
                "size": int(item.get("size", 0) or 0),
                "html_url": item.get("html_url"),
                "download_url": item.get("download_url"),
            }
        )
    out.sort(key=lambda x: (x.get("type") != "dir", str(x.get("name") or "").lower()))
    return out


def read_github_repo_file(repo: str, path: str) -> Dict[str, Any]:
    clean_repo = repo.strip()
    clean_path = path.strip().strip("/")
    if not clean_repo or "/" not in clean_repo:
        raise ValueError("repo must be in owner/name format")
    if not clean_path:
        raise ValueError("path is required for file read")
    url = f"https://api.github.com/repos/{quote(clean_repo)}/contents/{quote(clean_path)}"
    payload = _gh_get(url)
    if payload.get("type") != "file":
        raise ValueError("path is not a file")
    encoded = str(payload.get("content", "")).replace("\n", "")
    encoding = str(payload.get("encoding", "base64"))
    if encoding != "base64":
        raise ValueError(f"unsupported encoding: {encoding}")
    content = base64.b64decode(encoded.encode("utf-8")).decode("utf-8", errors="replace")
    return {
        "repo": clean_repo,
        "path": clean_path,
        "name": payload.get("name"),
        "size": int(payload.get("size", 0) or 0),
        "content": content,
        "html_url": payload.get("html_url"),
    }

