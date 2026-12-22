"""Sign in with Google (OAuth 2.0 authorization-code flow, server side).

/auth/google/          -> redirects the browser to Google's consent screen
/auth/google/callback/ -> exchanges the code (with the client secret), verifies the
                          ID token, finds or creates the user, sets the refresh cookie
                          and redirects back into the single-page app, which then
                          restores the session through /auth/refresh/.
"""
import json
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

import jwt
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from itsdangerous import BadSignature, URLSafeTimedSerializer
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import settings
from ..countries import COUNTRIES
from ..db import get_db
from ..deps import no_store_headers
from ..models import User
from ..security import make_password
from .accounts import revoke, set_refresh_cookie, start_session

router = APIRouter(tags=["auth"])

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
ISSUERS = {"accounts.google.com", "https://accounts.google.com"}
STATE_COOKIE = "cine_google_state"
STATE_PATH = "/api/v1/auth/google/"
STATE_MAX_AGE = 600


def signer():
    return URLSafeTimedSerializer(settings.SECRET_KEY, salt="google-state")


def configured():
    return bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET)


def redirect_uri(request: Request):
    if settings.GOOGLE_REDIRECT_URI:
        return settings.GOOGLE_REDIRECT_URI
    return f"{request.url.scheme}://{request.headers.get('host', request.url.netloc)}{STATE_PATH}callback/"


def back_to_app(path="/", error=None):
    if error:
        path = "/login?" + urllib.parse.urlencode({"google_error": error})
    response = RedirectResponse(path, status_code=302)
    response.delete_cookie(STATE_COOKIE, path=STATE_PATH, samesite="lax")
    return no_store_headers(response)


def safe_next(value):
    # Only same-site absolute paths; never "//host" or full URLs.
    if isinstance(value, str) and value.startswith("/") and not value.startswith("//"):
        return value
    return "/profile"


def exchange_code(request, code):
    body = urllib.parse.urlencode({
        "code": code,
        "client_id": settings.GOOGLE_CLIENT_ID,
        "client_secret": settings.GOOGLE_CLIENT_SECRET,
        "redirect_uri": redirect_uri(request),
        "grant_type": "authorization_code",
    }).encode()
    req = urllib.request.Request(TOKEN_URL, data=body, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as response:
        return json.load(response)


def verified_claims(id_token):
    # The token came straight from Google's token endpoint over TLS, so per OpenID
    # Connect the signature check may be skipped; the claims must still be checked.
    claims = jwt.decode(id_token, options={"verify_signature": False})
    if claims.get("aud") != settings.GOOGLE_CLIENT_ID or claims.get("iss") not in ISSUERS:
        raise ValueError("token not issued for this app")
    if int(claims.get("exp", 0)) < time.time():
        raise ValueError("token expired")
    if not claims.get("email") or claims.get("email_verified") not in (True, "true"):
        raise ValueError("email not verified")
    return claims


def unique_username(db: Session, email):
    base = re.sub(r"[^\w.@+-]", "", email.split("@")[0])[:140] or "user"
    candidate, n = base, 1
    while db.scalar(select(User.id).where(func.lower(User.username) == candidate.lower())) is not None:
        n += 1
        candidate = f"{base}{n}"
    return candidate


def user_for(db: Session, claims, region):
    email = claims["email"].lower()
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    if user:
        return user, False
    user = User(username=unique_username(db, email), email=email, region=region,
                first_name=claims.get("given_name", "")[:150], last_name=claims.get("family_name", "")[:150],
                password=make_password(None))
    db.add(user)
    db.flush()
    return user, True


@router.get("/auth/google/")
def google_start(request: Request):
    if not configured():
        return back_to_app(error="Google sign-in is not configured.")
    region = request.query_params.get("region", "").upper()
    state = {
        "nonce": secrets.token_urlsafe(24),
        "next": safe_next(request.query_params.get("next")),
        "region": region if region in COUNTRIES else "IN",
    }
    params = urllib.parse.urlencode({
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": redirect_uri(request),
        "response_type": "code",
        "scope": "openid email profile",
        "state": state["nonce"],
        "prompt": "select_account",
    })
    response = RedirectResponse(f"{AUTH_URL}?{params}", status_code=302)
    # Lax (not Strict) so the cookie comes back on Google's top-level redirect.
    response.set_cookie(STATE_COOKIE, signer().dumps(state), path=STATE_PATH, max_age=STATE_MAX_AGE,
                        httponly=True, secure=not settings.DEBUG, samesite="lax")
    return no_store_headers(response)


@router.get("/auth/google/callback/")
def google_callback(request: Request, db: Session = Depends(get_db)):
    try:
        state = signer().loads(request.cookies.get(STATE_COOKIE, ""), max_age=STATE_MAX_AGE)
    except BadSignature:
        return back_to_app(error="Google sign-in expired. Please try again.")
    params = request.query_params
    if not secrets.compare_digest(state["nonce"], params.get("state", "")):
        return back_to_app(error="Google sign-in could not be verified. Please try again.")
    if params.get("error") or not params.get("code"):
        return back_to_app(error="Google sign-in was cancelled.")
    try:
        tokens = exchange_code(request, params["code"])
        claims = verified_claims(tokens["id_token"])
    except (urllib.error.URLError, KeyError, ValueError, jwt.PyJWTError):
        return back_to_app(error="Google sign-in failed. Please try again.")
    try:
        user, created = user_for(db, claims, state["region"])
        if not user.is_active:
            db.rollback()
            return back_to_app(error="This account is disabled.")
        revoke(request, db)
        refresh = start_session(db, user)
        db.commit()
    except IntegrityError:
        db.rollback()
        return back_to_app(error="Google sign-in failed. Please try again.")
    # New accounts go through the same onboarding as the regular sign-up.
    response = back_to_app("/favourites" if created else state["next"])
    return set_refresh_cookie(response, refresh)
