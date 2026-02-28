from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException
from psycopg.rows import dict_row

from ..db import get_conn
from ..dependencies import current_user
from ..schemas import AuthResponse, LoginRequest, RegisterRequest, UserResponse
from ..security import build_access_token, hash_password, verify_password

router = APIRouter()


@router.post("/api/auth/register", response_model=AuthResponse)
def register(req: RegisterRequest) -> AuthResponse:
    password_hash = hash_password(req.password)
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                INSERT INTO users(email, password_hash, display_name)
                VALUES (%s, %s, %s)
                RETURNING id, email
                """,
                (req.email, password_hash, req.display_name),
            )
            user = cur.fetchone()
            token, jti, expires_at = build_access_token(user_id=str(user["id"]), email=user["email"])
            cur.execute(
                """
                INSERT INTO sessions(user_id, token_jti, expires_at)
                VALUES (%s, %s, %s)
                """,
                (user["id"], jti, expires_at),
            )
        conn.commit()
    return AuthResponse(access_token=token, expires_at=expires_at.isoformat())


@router.post("/api/auth/login", response_model=AuthResponse)
def login(req: LoginRequest) -> AuthResponse:
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT id, email, password_hash FROM users WHERE email = %s", (req.email,))
            user = cur.fetchone()
            if not user or not verify_password(req.password, user["password_hash"]):
                raise HTTPException(status_code=401, detail="Invalid credentials")
            token, jti, expires_at = build_access_token(user_id=str(user["id"]), email=user["email"])
            cur.execute(
                "INSERT INTO sessions(user_id, token_jti, expires_at) VALUES (%s, %s, %s)",
                (user["id"], jti, expires_at),
            )
        conn.commit()
    return AuthResponse(access_token=token, expires_at=expires_at.isoformat())


@router.get("/api/auth/me", response_model=UserResponse)
def me(user: Dict[str, Any] = Depends(current_user)) -> UserResponse:
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT id, email, display_name FROM users WHERE id = %s", (user["user_id"],))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="User not found")
    return UserResponse(id=str(row["id"]), email=row["email"], display_name=row["display_name"])

