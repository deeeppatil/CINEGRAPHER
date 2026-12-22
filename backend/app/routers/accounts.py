import unicodedata
from datetime import datetime, timezone

from fastapi import APIRouter, Body, Depends, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import tokens
from ..config import settings
from ..countries import COUNTRIES
from ..db import get_db, now
from ..deps import (
    client_ident, csrf_token, enforce_csrf, member, never_cache, no_store, no_store_headers, throttle,
    user_for_token,
)
from ..errors import AuthenticationFailed, ValidationError
from ..models import LoginSession, User
from ..security import check_password, dummy_check, make_password, validate_password
from ..validation import USERNAME, Form

router = APIRouter(tags=["auth"])

COOKIE = "cine_refresh"
PATH = "/api/v1/auth/"
USERNAME_MESSAGE = ("Enter a valid username. This value may contain only letters, numbers, "
                    "and @/./+/-/_ characters.")


def profile(user: User) -> dict:
    return {"id": user.id, "username": user.username, "email": user.email, "region": user.region}


def current_refresh(request: Request):
    raw = request.cookies.get(COOKIE)
    if raw:
        try:
            return tokens.decode(raw, "refresh")
        except tokens.TokenError:
            pass
    return None


def revoke(request: Request, db: Session):
    token = current_refresh(request)
    if token:
        try:
            user_id = int(token["user_id"])
        except (KeyError, TypeError, ValueError):
            return
        db.execute(delete(LoginSession).where(LoginSession.id == token.get("sid"), LoginSession.user_id == user_id))


def start_session(db: Session, user: User, session: LoginSession | None = None) -> tokens.RefreshToken:
    refresh = tokens.RefreshToken.for_user(user)
    if session is None:
        session = LoginSession(user_id=user.id)
        db.add(session)
    session.refresh_jti = refresh["jti"]
    session.expires_at = datetime.fromtimestamp(refresh["exp"], timezone.utc)
    db.flush()
    refresh["sid"] = session.id
    return refresh


def set_refresh_cookie(response: Response, refresh: tokens.RefreshToken) -> Response:
    response.set_cookie(
        COOKIE, str(refresh), path=PATH, httponly=True, secure=not settings.DEBUG,
        samesite="strict", max_age=int(refresh.lifetime.total_seconds()),
    )
    return response


def issue(db: Session, user: User, session=None, status=200) -> JSONResponse:
    refresh = start_session(db, user, session)
    db.commit()
    response = JSONResponse({"access": refresh.access_token, "user": profile(user)}, status_code=status)
    return no_store_headers(set_refresh_cookie(response, refresh))


def session_guard(scope: str, check_csrf: bool = True):
    """The auth endpoints: their own throttle scope, no bearer check, CSRF on POST."""
    def dependency(request: Request, response: Response):
        never_cache(response)
        throttle(scope, client_ident(request))
        if check_csrf:
            enforce_csrf(request)
    return dependency


@router.get("/auth/csrf/", dependencies=[Depends(session_guard("session", check_csrf=False))])
def csrf(request: Request, response: Response):
    """Send the csrf field as X-CSRFToken on all authentication POST requests."""
    return {"csrf": csrf_token(request, response), "has_session": COOKIE in request.cookies}


def username_errors(db: Session, form: Form, exclude_id=None):
    name = form.values.get("username")
    if name is None:
        return
    taken = select(User.id).where(User.username == name)
    if exclude_id is not None:
        taken = taken.where(User.id != exclude_id)
    if db.scalar(taken) is not None:
        form.fail("username", "A user with that username already exists.")


@router.post("/auth/signup/", status_code=201, dependencies=[Depends(session_guard("credentials"))])
def signup(request: Request, payload=Body(None), db: Session = Depends(get_db)):
    form = Form(payload)
    form.char("username", max_length=150, pattern=USERNAME, pattern_message=USERNAME_MESSAGE)
    if form.values.get("username"):
        form.values["username"] = unicodedata.normalize("NFKC", form.values["username"])
    username_errors(db, form)
    email = form.email("email")
    form.char("password", max_length=128, trim=False)
    form.choice("region", COUNTRIES)
    if email and "email" not in form.errors:
        if db.scalar(select(User.id).where(func.lower(User.email) == email.lower())) is not None:
            form.fail("email", "This email is already registered.")
        else:
            form.values["email"] = email.lower()
    data = form.check()
    problems = validate_password(data["password"], {"username": data["username"], "email": data["email"]})
    if problems:
        raise ValidationError({"password": problems})
    user = User(username=data["username"], email=data["email"], region=data["region"],
                password=make_password(data["password"]))
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ValidationError("That username or email is already registered.")
    revoke(request, db)
    return issue(db, user, status=201)


@router.post("/auth/login/", dependencies=[Depends(session_guard("credentials"))])
def login(request: Request, payload=Body(None), db: Session = Depends(get_db)):
    form = Form(payload)
    form.char("username", max_length=150)
    form.char("password", max_length=128, trim=False)
    data = form.check()
    user = db.scalar(select(User).where(User.username == data["username"]))
    if user is None:
        dummy_check()
    if user is None or not check_password(data["password"], user.password) or not user.is_active:
        return JSONResponse({"detail": "Incorrect username or password."}, status_code=401,
                            headers=no_store())
    revoke(request, db)
    return issue(db, user)


@router.post("/auth/refresh/", dependencies=[Depends(session_guard("session"))])
def refresh(request: Request, db: Session = Depends(get_db)):
    """Rotate the HttpOnly refresh cookie. Only the current token can be used."""
    token = current_refresh(request)
    if token:
        try:
            user_id = int(token["user_id"])
        except (KeyError, TypeError, ValueError):
            user_id = None
        session = db.scalar(select(LoginSession).where(
            LoginSession.id == token.get("sid"), LoginSession.user_id == user_id,
            LoginSession.refresh_jti == token["jti"], LoginSession.expires_at > now(),
        ).with_for_update()) if user_id is not None else None
        if session:
            try:
                user = user_for_token(db, token)
            except AuthenticationFailed:
                db.delete(session)
                db.commit()
            else:
                return issue(db, user, session)
    return JSONResponse({"detail": "Please log in again."}, status_code=401,
                        headers=no_store())


@router.post("/auth/logout/", status_code=204, dependencies=[Depends(session_guard("session"))])
def logout(request: Request, db: Session = Depends(get_db)):
    revoke(request, db)
    db.commit()
    response = no_store_headers(Response(status_code=204))
    response.delete_cookie(COOKIE, path=PATH, samesite="strict")
    return response


@router.get("/me/", tags=["profile"], dependencies=[Depends(never_cache)])
def me(user: User = Depends(member)):
    return profile(user)


@router.patch("/me/", tags=["profile"], dependencies=[Depends(never_cache)])
def update_me(payload=Body(None), user: User = Depends(member), db: Session = Depends(get_db)):
    form = Form(payload)
    if "username" in form.data:
        form.char("username", max_length=150, pattern=USERNAME, pattern_message=USERNAME_MESSAGE)
        username_errors(db, form, exclude_id=user.id)
    if "region" in form.data:
        form.choice("region", COUNTRIES)
    data = form.check()
    user = db.merge(user)
    for key, value in data.items():
        setattr(user, key, value)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ValidationError("That username is taken.")
    return profile(user)
