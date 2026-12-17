"""Small crypto helpers. Nothing here touches disk or a database."""

from __future__ import annotations

import base64
import json
import secrets

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer


def _derive(secret: str, purpose: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=purpose).derive(
        secret.encode()
    )


class TokenBox:
    """Encrypts Canvas tokens before they go into the (signed) session cookie.

    Flask signs its session cookie but does not encrypt it, so tokens are
    sealed separately with a key derived from SESSION_SECRET.
    """

    def __init__(self, session_secret: str, purpose: bytes = b"canvas-token"):
        # A different purpose gives a different key, so a token sealed for
        # one use (Blackbaud's, say) can never be opened as another's.
        self._fernet = Fernet(base64.urlsafe_b64encode(_derive(session_secret, purpose)))

    def seal(self, payload: dict) -> str:
        return self._fernet.encrypt(json.dumps(payload).encode()).decode()

    def open(self, sealed: str | None) -> dict | None:
        if not sealed:
            return None
        try:
            return json.loads(self._fernet.decrypt(sealed.encode()))
        except (InvalidToken, ValueError):
            return None


class StateSigner:
    """Signs short-lived values (OIDC state, OAuth state) so they can be
    checked on the way back without server-side storage."""

    def __init__(self, session_secret: str):
        self._s = URLSafeTimedSerializer(
            base64.urlsafe_b64encode(_derive(session_secret, b"state")).decode(),
            salt="canvas-insights-state",
        )

    def dumps(self, data: dict) -> str:
        return self._s.dumps(data)

    def loads(self, token: str, max_age: int) -> dict | None:
        try:
            return self._s.loads(token, max_age=max_age)
        except (BadSignature, SignatureExpired):
            return None


def random_token() -> str:
    return secrets.token_urlsafe(24)


def flask_secret(session_secret: str) -> bytes:
    return _derive(session_secret, b"flask-session")
