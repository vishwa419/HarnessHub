from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import Header, HTTPException
from psycopg.rows import dict_row

from .config import DEV_NO_AUTH
from .db import get_conn
from .security import decode_access_token


def _parse_bearer(authorization: Optional[str]) -> str:
    if not authorization:
        raise HTTPException(status_code=401, detail="Missing Authorization header")
    parts = authorization.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(status_code=401, detail="Invalid Authorization header")
    return parts[1]


def current_user(authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    token = _parse_bearer(authorization)
    try:
        claims = decode_access_token(token)
    except Exception as err:
        raise HTTPException(status_code=401, detail=f"Invalid token: {err}") from err
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT s.id, s.revoked_at, s.expires_at
                FROM sessions s
                WHERE s.token_jti = %s
                """,
                (claims.get("jti"),),
            )
            session = cur.fetchone()
            if not session:
                raise HTTPException(status_code=401, detail="Session not found")
            if session["revoked_at"] is not None:
                raise HTTPException(status_code=401, detail="Session revoked")
            if session["expires_at"] < datetime.now(timezone.utc):
                raise HTTPException(status_code=401, detail="Session expired")
    return {"user_id": claims["sub"], "email": claims["email"]}


def current_actor(authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    if not authorization and DEV_NO_AUTH:
        return {"user_id": "dev-local", "email": "local-dev@harnesshub"}
    return current_user(authorization)

