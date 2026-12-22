"""JWTs in the same format djangorestframework-simplejwt produced.

HS256 tokens signed with JWT_SIGNING_KEY carrying token_type, exp, iat, jti,
user_id (a string), sid (the LoginSession id) and hash_password (an uppercase
MD5 of the stored password hash, so a password change revokes every token).
Refresh cookies issued by the Django backend therefore keep working.
"""
import hashlib
import uuid
from datetime import datetime, timezone

import jwt

from .config import settings

ALGORITHM = "HS256"


class TokenError(Exception):
    pass


def password_fingerprint(password_hash: str) -> str:
    return hashlib.md5(password_hash.encode()).hexdigest().upper()


def _encode(claims: dict) -> str:
    return jwt.encode(claims, settings.JWT_SIGNING_KEY, algorithm=ALGORITHM)


class RefreshToken:
    def __init__(self, payload: dict):
        self.payload = payload

    @classmethod
    def for_user(cls, user, issued: datetime | None = None):
        issued = issued or datetime.now(timezone.utc)
        payload = {
            "token_type": "refresh",
            "exp": int((issued + settings.REFRESH_TOKEN_LIFETIME).timestamp()),
            "iat": int(issued.timestamp()),
            "jti": uuid.uuid4().hex,
            "user_id": str(user.id),
            "hash_password": password_fingerprint(user.password),
        }
        token = cls(payload)
        token.issued = issued
        return token

    def __getitem__(self, key):
        return self.payload[key]

    def __setitem__(self, key, value):
        self.payload[key] = value

    def get(self, key, default=None):
        return self.payload.get(key, default)

    @property
    def lifetime(self):
        return settings.REFRESH_TOKEN_LIFETIME

    @property
    def access_token(self) -> str:
        # Copy every claim except the ones that identify the refresh token itself.
        issued = getattr(self, "issued", datetime.now(timezone.utc))
        claims = {k: v for k, v in self.payload.items() if k not in ("token_type", "exp", "jti", "iat")}
        claims.update(
            token_type="access",
            exp=int((issued + settings.ACCESS_TOKEN_LIFETIME).timestamp()),
            iat=int(issued.timestamp()),
            jti=uuid.uuid4().hex,
        )
        return _encode(claims)

    def __str__(self):
        return _encode(self.payload)


def decode(raw: str, token_type: str) -> dict:
    try:
        payload = jwt.decode(raw, settings.JWT_SIGNING_KEY, algorithms=[ALGORITHM])
    except jwt.PyJWTError as exc:
        raise TokenError("Token is invalid or expired") from exc
    if payload.get("token_type") != token_type or "jti" not in payload:
        raise TokenError("Token has wrong type")
    return payload
