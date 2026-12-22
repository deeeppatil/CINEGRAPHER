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
from django.conf import settings
from django.core import signing
from django.db import IntegrityError, transaction
from django.http import HttpResponseRedirect
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.cache import never_cache
from django_countries import countries

from .models import User
from .views import revoke, set_refresh_cookie, start_session

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
ISSUERS = {"accounts.google.com", "https://accounts.google.com"}
STATE_COOKIE = "cine_google_state"
STATE_PATH = "/api/v1/auth/google/"
STATE_MAX_AGE = 600


def configured():
    return bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET)


def redirect_uri(request):
    return settings.GOOGLE_REDIRECT_URI or request.build_absolute_uri(STATE_PATH + "callback/")


def back_to_app(path="/", error=None):
    if error:
        path = "/login?" + urllib.parse.urlencode({"google_error": error})
    response = HttpResponseRedirect(path)
    response.delete_cookie(STATE_COOKIE, path=STATE_PATH, samesite="Lax")
    return response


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


def unique_username(email):
    base = re.sub(r"[^\w.@+-]", "", email.split("@")[0])[:140] or "user"
    candidate, n = base, 1
    while User.objects.filter(username__iexact=candidate).exists():
        n += 1
        candidate = f"{base}{n}"
    return candidate


def user_for(claims, region):
    email = claims["email"].lower()
    user = User.objects.filter(email__iexact=email).first()
    if user:
        return user, False
    user = User(username=unique_username(email), email=email, region=region,
                first_name=claims.get("given_name", "")[:150], last_name=claims.get("family_name", "")[:150])
    user.set_unusable_password()
    user.save()
    return user, True


@method_decorator(never_cache, name="dispatch")
class GoogleStart(View):
    def get(self, request):
        if not configured():
            return back_to_app(error="Google sign-in is not configured.")
        region = request.GET.get("region", "").upper()
        state = {
            "nonce": secrets.token_urlsafe(24),
            "next": safe_next(request.GET.get("next")),
            "region": region if region in dict(countries) else "IN",
        }
        params = urllib.parse.urlencode({
            "client_id": settings.GOOGLE_CLIENT_ID,
            "redirect_uri": redirect_uri(request),
            "response_type": "code",
            "scope": "openid email profile",
            "state": state["nonce"],
            "prompt": "select_account",
        })
        response = HttpResponseRedirect(f"{AUTH_URL}?{params}")
        # Lax (not Strict) so the cookie comes back on Google's top-level redirect.
        response.set_cookie(
            STATE_COOKIE, signing.dumps(state, salt="google-state"), path=STATE_PATH,
            max_age=STATE_MAX_AGE, httponly=True, secure=not settings.DEBUG, samesite="Lax",
        )
        return response


@method_decorator(never_cache, name="dispatch")
class GoogleCallback(View):
    def get(self, request):
        try:
            state = signing.loads(request.COOKIES.get(STATE_COOKIE, ""), salt="google-state",
                                  max_age=STATE_MAX_AGE)
        except signing.BadSignature:
            return back_to_app(error="Google sign-in expired. Please try again.")
        if not secrets.compare_digest(state["nonce"], request.GET.get("state", "")):
            return back_to_app(error="Google sign-in could not be verified. Please try again.")
        if request.GET.get("error") or not request.GET.get("code"):
            return back_to_app(error="Google sign-in was cancelled.")
        try:
            tokens = exchange_code(request, request.GET["code"])
            claims = verified_claims(tokens["id_token"])
        except (urllib.error.URLError, KeyError, ValueError, jwt.PyJWTError):
            return back_to_app(error="Google sign-in failed. Please try again.")
        try:
            with transaction.atomic():
                user, created = user_for(claims, state["region"])
                if not user.is_active:
                    return back_to_app(error="This account is disabled.")
                revoke(request)
                refresh = start_session(user)
        except IntegrityError:
            return back_to_app(error="Google sign-in failed. Please try again.")
        # New accounts go through the same onboarding as the regular sign-up.
        response = back_to_app("/favourites" if created else state["next"])
        return set_refresh_cookie(response, refresh)
