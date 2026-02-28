from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional, Protocol
from uuid import uuid4


class SessionRepository(Protocol):
    def create_session(self, user_id: str, token_jti: str, expires_at: datetime) -> None:
        ...

    def get_session(self, token_jti: str) -> Optional[dict]:
        ...

    def revoke_session(self, token_jti: str) -> None:
        ...


@dataclass
class AuthSessionService:
    """
    Lightweight auth service used by module.auth scope.
    It keeps token lifecycle logic deterministic while delegating persistence.
    """

    repository: SessionRepository
    ttl_minutes: int = 60

    def create_session(self, user_id: str) -> dict:
        now = datetime.now(timezone.utc)
        token_jti = str(uuid4())
        expires_at = now + timedelta(minutes=self.ttl_minutes)
        self.repository.create_session(user_id=user_id, token_jti=token_jti, expires_at=expires_at)
        return {
            "tokenJti": token_jti,
            "issuedAt": now.isoformat(),
            "expiresAt": expires_at.isoformat(),
        }

    def validate_session(self, token_jti: str) -> bool:
        session = self.repository.get_session(token_jti)
        if not session:
            return False
        if session.get("revoked_at"):
            return False
        expires_at = session.get("expires_at")
        if not isinstance(expires_at, datetime):
            return False
        return expires_at >= datetime.now(timezone.utc)

    def revoke_session(self, token_jti: str) -> None:
        self.repository.revoke_session(token_jti)

