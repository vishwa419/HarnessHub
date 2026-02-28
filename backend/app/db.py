from __future__ import annotations

from contextlib import contextmanager
import json
from typing import Any, Dict, List, Optional

import psycopg
from psycopg.rows import dict_row

from .config import DATABASE_URL


@contextmanager
def get_conn():
    conn = psycopg.connect(DATABASE_URL)
    try:
        yield conn
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto;")
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                  email TEXT UNIQUE NOT NULL,
                  password_hash TEXT NOT NULL,
                  display_name TEXT,
                  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                  user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                  token_jti TEXT NOT NULL UNIQUE,
                  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                  expires_at TIMESTAMPTZ NOT NULL,
                  revoked_at TIMESTAMPTZ
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS projects (
                  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                  project_key TEXT NOT NULL UNIQUE,
                  name TEXT NOT NULL,
                  current_profile JSONB NOT NULL DEFAULT '{}'::jsonb,
                  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS project_snapshots (
                  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                  project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                  source TEXT NOT NULL,
                  actor_email TEXT,
                  profile JSONB NOT NULL DEFAULT '{}'::jsonb,
                  harness_state JSONB NOT NULL DEFAULT '{}'::jsonb,
                  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
                  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS project_intent_files (
                  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                  project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                  path TEXT NOT NULL,
                  content TEXT NOT NULL,
                  content_sha256 TEXT NOT NULL,
                  source TEXT NOT NULL DEFAULT 'db',
                  updated_by TEXT,
                  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                  UNIQUE (project_id, path)
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS project_intent_drafts (
                  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                  project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                  draft_id TEXT NOT NULL,
                  path TEXT NOT NULL,
                  content TEXT NOT NULL,
                  status TEXT NOT NULL DEFAULT 'draft',
                  allow_commit BOOLEAN,
                  summary TEXT,
                  review_report JSONB NOT NULL DEFAULT '{}'::jsonb,
                  actor_email TEXT,
                  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                  UNIQUE (project_id, draft_id)
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS project_runs (
                  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                  project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                  run_id TEXT NOT NULL UNIQUE,
                  trigger TEXT NOT NULL,
                  actor_email TEXT,
                  commit_sha TEXT,
                  status TEXT NOT NULL DEFAULT 'running',
                  snapshot_path TEXT,
                  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
                  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS project_artifacts (
                  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                  project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                  run_id TEXT,
                  artifact_type TEXT NOT NULL,
                  payload JSONB NOT NULL DEFAULT '{}'::jsonb,
                  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS project_task_runs (
                  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                  project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                  run_id TEXT,
                  task_id TEXT,
                  module_id TEXT,
                  status TEXT NOT NULL,
                  blocked BOOLEAN NOT NULL DEFAULT FALSE,
                  violations JSONB NOT NULL DEFAULT '[]'::jsonb,
                  actor_email TEXT,
                  occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                  payload JSONB NOT NULL DEFAULT '{}'::jsonb
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS project_flow_events (
                  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                  project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                  run_id TEXT,
                  event_type TEXT NOT NULL,
                  refs JSONB NOT NULL DEFAULT '{}'::jsonb,
                  meta JSONB NOT NULL DEFAULT '{}'::jsonb,
                  occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                  payload JSONB NOT NULL DEFAULT '{}'::jsonb
                );
                """
            )
        conn.commit()


def upsert_project(
    *,
    project_key: str,
    name: str,
    current_profile: Dict[str, Any],
) -> str:
    profile_json = json.dumps(current_profile)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO projects (project_key, name, current_profile)
                VALUES (%s, %s, %s::jsonb)
                ON CONFLICT (project_key) DO UPDATE
                SET
                  name = EXCLUDED.name,
                  current_profile = EXCLUDED.current_profile,
                  updated_at = NOW()
                RETURNING id::text
                """,
                (project_key, name, profile_json),
            )
            project_id = str(cur.fetchone()[0])
        conn.commit()
    return project_id


def insert_project_snapshot(
    *,
    project_id: str,
    source: str,
    actor_email: Optional[str],
    profile: Dict[str, Any],
    harness_state: Dict[str, Any],
    metadata: Dict[str, Any],
) -> str:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO project_snapshots (
                  project_id, source, actor_email, profile, harness_state, metadata
                )
                VALUES (%s::uuid, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb)
                RETURNING id::text
                """,
                (
                    project_id,
                    source,
                    actor_email,
                    json.dumps(profile),
                    json.dumps(harness_state),
                    json.dumps(metadata),
                ),
            )
            snapshot_id = str(cur.fetchone()[0])
        conn.commit()
    return snapshot_id


def list_projects(limit: int = 50) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT
                  p.id::text AS id,
                  p.project_key,
                  p.name,
                  p.current_profile,
                  p.created_at,
                  p.updated_at,
                  (
                    SELECT COUNT(*)
                    FROM project_snapshots s
                    WHERE s.project_id = p.id
                  )::int AS snapshot_count
                FROM projects p
                ORDER BY p.updated_at DESC
                LIMIT %s
                """,
                (max(1, min(limit, 200)),),
            )
            rows = cur.fetchall() or []
    return [dict(r) for r in rows]


def list_project_snapshots(project_id: str, limit: int = 50) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT
                  s.id::text AS id,
                  s.project_id::text AS project_id,
                  s.source,
                  s.actor_email,
                  s.profile,
                  s.metadata,
                  s.created_at
                FROM project_snapshots s
                WHERE s.project_id = %s::uuid
                ORDER BY s.created_at DESC
                LIMIT %s
                """,
                (project_id, max(1, min(limit, 200))),
            )
            rows = cur.fetchall() or []
    return [dict(r) for r in rows]


def get_latest_project_snapshot(project_id: str) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT
                  s.id::text AS id,
                  s.project_id::text AS project_id,
                  s.source,
                  s.actor_email,
                  s.profile,
                  s.harness_state,
                  s.metadata,
                  s.created_at
                FROM project_snapshots s
                WHERE s.project_id = %s::uuid
                ORDER BY s.created_at DESC
                LIMIT 1
                """,
                (project_id,),
            )
            row = cur.fetchone()
    return dict(row) if row else None


def list_project_intent_files(project_id: str) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT path, content, updated_at
                FROM project_intent_files
                WHERE project_id = %s::uuid
                ORDER BY path ASC
                """,
                (project_id,),
            )
            rows = cur.fetchall() or []
    return [dict(r) for r in rows]


def upsert_project_intent_file(
    *,
    project_id: str,
    path: str,
    content: str,
    content_sha256: str,
    source: str,
    updated_by: Optional[str],
) -> None:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO project_intent_files (project_id, path, content, content_sha256, source, updated_by)
                VALUES (%s::uuid, %s, %s, %s, %s, %s)
                ON CONFLICT (project_id, path) DO UPDATE
                SET content = EXCLUDED.content,
                    content_sha256 = EXCLUDED.content_sha256,
                    source = EXCLUDED.source,
                    updated_by = EXCLUDED.updated_by,
                    updated_at = NOW()
                """,
                (project_id, path, content, content_sha256, source, updated_by),
            )
        conn.commit()


def get_project_intent_file(project_id: str, path: str) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT path, content, updated_at
                FROM project_intent_files
                WHERE project_id = %s::uuid AND path = %s
                LIMIT 1
                """,
                (project_id, path),
            )
            row = cur.fetchone()
    return dict(row) if row else None


def upsert_project_intent_draft(
    *,
    project_id: str,
    draft_id: str,
    path: str,
    content: str,
    status: str,
    actor_email: Optional[str],
    allow_commit: Optional[bool] = None,
    summary: Optional[str] = None,
    review_report: Optional[Dict[str, Any]] = None,
) -> None:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO project_intent_drafts (project_id, draft_id, path, content, status, actor_email, allow_commit, summary, review_report)
                VALUES (%s::uuid, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
                ON CONFLICT (project_id, draft_id) DO UPDATE
                SET path = EXCLUDED.path,
                    content = EXCLUDED.content,
                    status = EXCLUDED.status,
                    actor_email = EXCLUDED.actor_email,
                    allow_commit = EXCLUDED.allow_commit,
                    summary = EXCLUDED.summary,
                    review_report = EXCLUDED.review_report,
                    updated_at = NOW()
                """,
                (project_id, draft_id, path, content, status, actor_email, allow_commit, summary, json.dumps(review_report or {})),
            )
        conn.commit()


def get_project_intent_draft(project_id: str, draft_id: str) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT draft_id, path, content, status, allow_commit, summary, review_report, updated_at
                FROM project_intent_drafts
                WHERE project_id = %s::uuid AND draft_id = %s
                LIMIT 1
                """,
                (project_id, draft_id),
            )
            row = cur.fetchone()
    return dict(row) if row else None


def upsert_project_run(
    *,
    project_id: str,
    run_id: str,
    trigger: str,
    actor_email: Optional[str],
    commit_sha: Optional[str],
    status: str = "running",
    snapshot_path: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> None:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO project_runs (project_id, run_id, trigger, actor_email, commit_sha, status, snapshot_path, metadata)
                VALUES (%s::uuid, %s, %s, %s, %s, %s, %s, %s::jsonb)
                ON CONFLICT (run_id) DO UPDATE
                SET status = EXCLUDED.status,
                    snapshot_path = COALESCE(EXCLUDED.snapshot_path, project_runs.snapshot_path),
                    metadata = EXCLUDED.metadata,
                    updated_at = NOW()
                """,
                (project_id, run_id, trigger, actor_email, commit_sha, status, snapshot_path, json.dumps(metadata or {})),
            )
        conn.commit()


def insert_project_artifact(*, project_id: str, run_id: Optional[str], artifact_type: str, payload: Dict[str, Any]) -> None:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO project_artifacts (project_id, run_id, artifact_type, payload)
                VALUES (%s::uuid, %s, %s, %s::jsonb)
                """,
                (project_id, run_id, artifact_type, json.dumps(payload)),
            )
        conn.commit()


def get_latest_project_artifact(project_id: str, artifact_type: str) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT payload, run_id, created_at
                FROM project_artifacts
                WHERE project_id = %s::uuid AND artifact_type = %s
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (project_id, artifact_type),
            )
            row = cur.fetchone()
    return dict(row) if row else None


def insert_project_task_run(*, project_id: str, run_id: Optional[str], payload: Dict[str, Any]) -> None:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO project_task_runs (project_id, run_id, task_id, module_id, status, blocked, violations, actor_email, payload)
                VALUES (%s::uuid, %s, %s, %s, %s, %s, %s::jsonb, %s, %s::jsonb)
                """,
                (
                    project_id,
                    run_id,
                    payload.get("taskId"),
                    payload.get("moduleId"),
                    str(payload.get("status", "Unknown")),
                    bool(payload.get("blocked", False)),
                    json.dumps(payload.get("violations", [])),
                    payload.get("actor"),
                    json.dumps(payload),
                ),
            )
        conn.commit()


def insert_project_flow_event(*, project_id: str, run_id: Optional[str], payload: Dict[str, Any]) -> None:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO project_flow_events (project_id, run_id, event_type, refs, meta, payload)
                VALUES (%s::uuid, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb)
                """,
                (
                    project_id,
                    run_id,
                    str(payload.get("type", "event")),
                    json.dumps(payload.get("refs", {})),
                    json.dumps(payload.get("meta", {})),
                    json.dumps(payload),
                ),
            )
        conn.commit()


def list_recent_project_task_runs(project_id: str, limit: int = 200) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT payload
                FROM project_task_runs
                WHERE project_id = %s::uuid
                ORDER BY occurred_at DESC
                LIMIT %s
                """,
                (project_id, max(1, min(limit, 1000))),
            )
            rows = cur.fetchall() or []
    payloads = [dict(r).get("payload", {}) for r in rows]
    payloads.reverse()
    return payloads


def list_recent_project_flow_events(project_id: str, limit: int = 400) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT payload
                FROM project_flow_events
                WHERE project_id = %s::uuid
                ORDER BY occurred_at DESC
                LIMIT %s
                """,
                (project_id, max(1, min(limit, 2000))),
            )
            rows = cur.fetchall() or []
    payloads = [dict(r).get("payload", {}) for r in rows]
    payloads.reverse()
    return payloads
