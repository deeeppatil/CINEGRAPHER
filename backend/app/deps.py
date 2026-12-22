"""Request dependencies: authentication, throttling, CSRF, caching headers, pagination.

Behaviour follows the Django REST Framework setup this replaces:
- a Bearer token is checked on every API endpoint, public ones included, so an
  expired token gets 401 and the frontend refreshes it;
- tokens must belong to a live LoginSession, an active user and the current password;
- anonymous clients are limited to 120 requests/min, users to 300/min, and the
  auth endpoints to 60/min (10/min for signup and login together);
- auth POSTs require the CSRF token from /auth/csrf/ and a trusted Origin.
"""
import secrets
import string
import time
from datetime import timezone
from email.utils import formatdate

from fastapi import Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import tokens
from .cache import throttle_store
from .config import settings
from .db import get_db, now
from .errors import AuthenticationFailed, NotAuthenticated, NotFound, PermissionDenied, Throttled
from .models import LoginSession, User

# --- Throttling ----------------------------------------------------------------------------


def client_ident(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return "".join(forwarded.split())
    return request.client.host if request.client else ""


def throttle(scope: str, ident: str):
    limit, duration = settings.THROTTLE_RATES[scope]
    key = f"throttle_{scope}_{ident}"
    moment = time.monotonic()
    history = [t for t in throttle_store.get(key, []) if t > moment - duration]
    if len(history) >= limit:
        wait = (duration - (moment - history[-1])) / max(1, limit - len(history) + 1)
        raise Throttled(wait)
    throttle_store.set(key, [moment, *history], timeout=duration)


def default_throttles(request: Request, user: User | None):
    if user is None:
        ident = client_ident(request)
        throttle("anon", ident)
        throttle("user", ident)
    else:
        throttle("user", str(user.id))


# --- Authentication ------------------------------------------------------------------------


def user_for_token(db: Session, payload: dict) -> User:
    """simplejwt's JWTAuthentication.get_user: user exists, is active, password unchanged."""
    try:
        user_id = int(payload["user_id"])
    except (KeyError, TypeError, ValueError):
        raise AuthenticationFailed("Token contained no recognizable user identification")
    user = db.get(User, user_id)
    if user is None:
        raise AuthenticationFailed("User not found")
    if not user.is_active:
        raise AuthenticationFailed("User is inactive")
    if payload.get("hash_password") != tokens.password_fingerprint(user.password):
        raise AuthenticationFailed("The user's password has been changed.")
    return user


def authenticate(request: Request, db: Session) -> User | None:
    header = request.headers.get("authorization", "").split()
    if not header or header[0].lower() != "bearer":
        return None
    if len(header) != 2:
        raise AuthenticationFailed("Invalid Authorization header.")
    try:
        payload = tokens.decode(header[1], "access")
    except tokens.TokenError:
        raise AuthenticationFailed("Given token not valid for any token type")
    user = user_for_token(db, payload)
    alive = db.scalar(select(LoginSession.id).where(
        LoginSession.id == payload.get("sid"), LoginSession.user_id == user.id,
        LoginSession.expires_at > now()))
    if alive is None:
        raise AuthenticationFailed("Session expired. Please log in again.")
    return user


def viewer(request: Request, db: Session = Depends(get_db)) -> User | None:
    """Public endpoint: an optional, but valid, signed-in user."""
    user = authenticate(request, db)
    default_throttles(request, user)
    return user


def member(request: Request, db: Session = Depends(get_db)) -> User:
    """Endpoint for signed-in users only."""
    user = authenticate(request, db)
    if user is None:
        raise NotAuthenticated()
    default_throttles(request, user)
    return user


# --- CSRF (Django-compatible masked tokens in the "csrftoken" cookie) ------------------------

CSRF_COOKIE = "csrftoken"
_CHARS = string.ascii_letters + string.digits
_SECRET_LENGTH = 32


def _mask(secret: str) -> str:
    mask = "".join(secrets.choice(_CHARS) for _ in range(_SECRET_LENGTH))
    pairs = zip((_CHARS.index(x) for x in secret), (_CHARS.index(y) for y in mask))
    return mask + "".join(_CHARS[(x + y) % len(_CHARS)] for x, y in pairs)


def _unmask(token: str) -> str:
    mask, cipher = token[:_SECRET_LENGTH], token[_SECRET_LENGTH:]
    pairs = zip((_CHARS.index(x) for x in cipher), (_CHARS.index(y) for y in mask))
    return "".join(_CHARS[x - y] for x, y in pairs)


def _secret(value: str | None) -> str | None:
    if not value or any(c not in _CHARS for c in value):
        return None
    if len(value) == _SECRET_LENGTH:
        return value
    if len(value) == 2 * _SECRET_LENGTH:
        return _unmask(value)
    return None


def csrf_token(request: Request, response: Response) -> str:
    """Return a masked token for the X-CSRFToken header, setting the cookie if needed."""
    secret = _secret(request.cookies.get(CSRF_COOKIE))
    if secret is None:
        secret = "".join(secrets.choice(_CHARS) for _ in range(_SECRET_LENGTH))
    response.set_cookie(CSRF_COOKIE, secret, max_age=31449600, path="/", httponly=True,
                        secure=not settings.DEBUG, samesite="lax")
    return _mask(secret)


def _origin_allowed(request: Request, origin: str) -> bool:
    own = f"{request.url.scheme}://{request.headers.get('host', '')}"
    return origin == own or origin in settings.CSRF_TRUSTED_ORIGINS


def enforce_csrf(request: Request):
    origin = request.headers.get("origin")
    if origin is not None and not _origin_allowed(request, origin):
        raise PermissionDenied(f"CSRF Failed: Origin checking failed - {origin} does not match any trusted origins.")
    if origin is None and request.url.scheme == "https":
        referer = request.headers.get("referer")
        if not referer:
            raise PermissionDenied("CSRF Failed: Referer checking failed - no Referer.")
        parts = referer.split("/")
        if len(parts) < 3 or not _origin_allowed(request, "/".join(parts[:3])):
            raise PermissionDenied("CSRF Failed: Referer checking failed - does not match any trusted origins.")
    secret = _secret(request.cookies.get(CSRF_COOKIE))
    if secret is None:
        raise PermissionDenied("CSRF Failed: CSRF cookie not set.")
    sent = _secret(request.headers.get("x-csrftoken"))
    if sent is None or not secrets.compare_digest(sent, secret):
        raise PermissionDenied("CSRF Failed: CSRF token missing or incorrect.")


# --- Response helpers ----------------------------------------------------------------------

NO_STORE = {"Cache-Control": "max-age=0, no-cache, no-store, must-revalidate, private"}


def never_cache(response: Response):
    """Django's never_cache decorator, as a dependency."""
    response.headers.update(NO_STORE)
    response.headers["Expires"] = formatdate(usegmt=True)


def no_store() -> dict:
    return {**NO_STORE, "Expires": formatdate(usegmt=True)}


def no_store_headers(response: Response) -> Response:
    never_cache(response)
    return response


def paginate(request: Request, items: list | None = None, *, total: int, fetch):
    """DRF PageNumberPagination: ?page=N, 20 per page, absolute next/previous links."""
    raw = request.query_params.get("page", "1")
    try:
        page = int(raw)
        if page < 1:
            raise ValueError
    except ValueError:
        raise NotFound("Invalid page.")
    size = settings.PAGE_SIZE
    pages = max(1, -(-total // size))
    if page > pages:
        raise NotFound("Invalid page.")
    rows = fetch((page - 1) * size, size)
    url = request.url

    def link(number):
        if number == 1:
            return str(url.remove_query_params("page"))
        return str(url.include_query_params(page=number))

    return rows, {
        "count": total,
        "next": link(page + 1) if page < pages else None,
        "previous": link(page - 1) if page > 1 else None,
    }


def iso(value):
    """DRF's datetime format: ISO 8601 in UTC with a trailing Z."""
    if value is None:
        return None
    text = value.astimezone(timezone.utc).isoformat()
    return text[:-6] + "Z" if text.endswith("+00:00") else text
