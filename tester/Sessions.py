"""Who is logged in, per browser.

Each browser gets a random session cookie with its first page. Logging in ties the operator to
that session only: the tabs of one browser share a login, other browsers and other PCs do not.
Sessions live in memory, so everybody logs in again after the tester restarts.

REST clients without a cookie send an operator's name and password with every request
(HTTP Basic authentication).
"""
from __future__ import annotations

import re
import secrets
import threading

COOKIE_NAME = 'tester_session'
_TOKEN = re.compile(r'[A-Za-z0-9_-]{43}')


class SessionStore:
    def __init__(self):
        self._lock = threading.Lock()
        self._operators: dict[str, dict] = {}

    @staticmethod
    def new_token() -> str:
        return secrets.token_urlsafe(32)

    @staticmethod
    def valid_token(token) -> bool:
        return bool(token) and _TOKEN.fullmatch(token) is not None

    def get(self, key: str | None) -> dict | None:
        with self._lock:
            return self._operators.get(key) if key else None

    def set(self, key: str, operator: dict | None) -> None:
        with self._lock:
            if operator is None:
                self._operators.pop(key, None)
            else:
                self._operators[key] = operator

    def operators(self) -> list[dict]:
        with self._lock:
            return list(self._operators.values())

    def refresh(self, operators: list[dict]) -> None:
        """Apply account changes: log out deleted or deactivated operators, update names and roles."""
        by_id = {o.get('id'): o for o in operators if o.get('active')}
        with self._lock:
            for key, op in list(self._operators.items()):
                current = by_id.get(op.get('id'))
                if current is None:
                    del self._operators[key]
                else:
                    self._operators[key] = {k: v for k, v in current.items() if k != 'password_hash'}
