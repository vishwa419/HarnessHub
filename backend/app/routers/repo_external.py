from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Query

from ..dependencies import current_actor
from ..schemas import GitHubRepoFileResponse, GitHubRepoTreeResponse
from ..services import list_github_repo_path, read_github_repo_file

router = APIRouter()


@router.get("/api/github/repo/tree", response_model=GitHubRepoTreeResponse)
def github_repo_tree(
    repo: str = Query(..., description="GitHub repo in owner/name format"),
    path: str = Query("", description="Folder path inside repo"),
    _: Dict[str, Any] = Depends(current_actor),
) -> GitHubRepoTreeResponse:
    try:
        items = list_github_repo_path(repo=repo, path=path)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    except Exception as err:
        raise HTTPException(status_code=500, detail=f"GitHub repo tree failed: {err}") from err
    return GitHubRepoTreeResponse(ok=True, repo=repo, path=path, items=items)


@router.get("/api/github/repo/file", response_model=GitHubRepoFileResponse)
def github_repo_file(
    repo: str = Query(..., description="GitHub repo in owner/name format"),
    path: str = Query(..., description="File path inside repo"),
    _: Dict[str, Any] = Depends(current_actor),
) -> GitHubRepoFileResponse:
    try:
        data = read_github_repo_file(repo=repo, path=path)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    except Exception as err:
        raise HTTPException(status_code=500, detail=f"GitHub file read failed: {err}") from err
    return GitHubRepoFileResponse(ok=True, **data)

