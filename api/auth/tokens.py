"""The session token is encrypted and signed (Fernet = AES-128-CBC + HMAC). Users cannot read or edit it."""
import json

from cryptography.fernet import Fernet, InvalidToken


class Sealer:
    def __init__(self, key):
        self._f = Fernet(key)

    def seal(self, payload: dict) -> str:
        return self._f.encrypt(json.dumps(payload, separators=(",", ":")).encode()).decode()

    def open(self, token: str, now: float):
        """Returns the payload, or None if it was altered, forged, malformed or has expired."""
        try:
            p = json.loads(self._f.decrypt(token.encode()))
        except (InvalidToken, ValueError, UnicodeError):
            return None
        if not isinstance(p, dict) or p.get("exp", 0) < now or "sid" not in p:
            return None
        return p
