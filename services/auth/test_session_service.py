from __future__ import annotations

from datetime import datetime, timedelta, timezone
import unittest

from session_service import AuthSessionService


class InMemorySessionRepository:
    def __init__(self) -> None:
        self.sessions = {}

    def create_session(self, user_id: str, token_jti: str, expires_at: datetime) -> None:
        self.sessions[token_jti] = {
            "user_id": user_id,
            "token_jti": token_jti,
            "expires_at": expires_at,
            "revoked_at": None,
        }

    def get_session(self, token_jti: str):
        return self.sessions.get(token_jti)

    def revoke_session(self, token_jti: str) -> None:
        if token_jti in self.sessions:
            self.sessions[token_jti]["revoked_at"] = datetime.now(timezone.utc)


class AuthSessionServiceTests(unittest.TestCase):
    def test_create_and_validate_session(self) -> None:
        repo = InMemorySessionRepository()
        service = AuthSessionService(repository=repo, ttl_minutes=30)
        created = service.create_session(user_id="u-1")
        self.assertIn("tokenJti", created)
        self.assertTrue(service.validate_session(created["tokenJti"]))

    def test_revoke_session_blocks_validation(self) -> None:
        repo = InMemorySessionRepository()
        service = AuthSessionService(repository=repo, ttl_minutes=30)
        created = service.create_session(user_id="u-2")
        service.revoke_session(created["tokenJti"])
        self.assertFalse(service.validate_session(created["tokenJti"]))

    def test_expired_session_is_invalid(self) -> None:
        repo = InMemorySessionRepository()
        service = AuthSessionService(repository=repo, ttl_minutes=30)
        created = service.create_session(user_id="u-3")
        repo.sessions[created["tokenJti"]]["expires_at"] = datetime.now(timezone.utc) - timedelta(minutes=1)
        self.assertFalse(service.validate_session(created["tokenJti"]))


if __name__ == "__main__":
    unittest.main()

