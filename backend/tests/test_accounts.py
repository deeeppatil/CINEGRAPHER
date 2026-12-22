import time
import urllib.parse
from datetime import timedelta
from http.cookies import SimpleCookie
from unittest import mock

import jwt
import pytest
from sqlalchemy import func, insert, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app import db as database
from app.config import settings
from app.db import now
from app.models import Genre, LoginSession, Movie, User, user_favourite_genres, user_favourite_movies
from app.routers.accounts import COOKIE

from .conftest import create_user

FIELDS = {"username": "viewer", "email": "Viewer@example.org", "password": "Cliff.Light-8731!!", "region": "IN"}


def cookie_attrs(response, name):
    for header in response.headers.get_list("set-cookie"):
        jar = SimpleCookie(header)
        if name in jar:
            return jar[name], header.lower()
    raise AssertionError(f"{name} not set")


class Auth:
    def __init__(self, client):
        self.client = client
        self.csrf = client.get("/api/v1/auth/csrf/").json()["csrf"]

    def post(self, action, data=None):
        return self.client.post(f"/api/v1/auth/{action}/", json=data or {}, headers={"X-CSRFToken": self.csrf})

    def signup(self, fields=FIELDS):
        response = self.post("signup", fields)
        assert response.status_code == 201, response.text
        self.client.headers["Authorization"] = "Bearer " + response.json()["access"]
        return response


@pytest.fixture
def auth(client):
    return Auth(client)


# --- Model constraints ---------------------------------------------------------------------

def test_email_unique_regardless_of_case(db):
    create_user(db, "viewer", "viewer@example.com")
    db.add(User(username="second", email="VIEWER@example.com", region="US", password="!"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_region_required(db):
    db.add(User(username="second", email="second@example.com", password="!"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_favourites_cannot_duplicate(db):
    user = create_user(db, "viewer", "viewer@example.com")
    film = Movie(provider="test", external_id="1", title="One", language="en")
    genre = Genre(provider="test", external_id="1", name="Drama")
    user.favourite_movies.append(film)
    user.favourite_genres.append(genre)
    db.commit()
    for table, column, record in ((user_favourite_movies, "movie_id", film),
                                  (user_favourite_genres, "genre_id", genre)):
        with pytest.raises(IntegrityError):
            db.execute(insert(table).values(user_id=user.id, **{column: record.id}))
        db.rollback()


# --- Authentication API --------------------------------------------------------------------

def test_signup_cookie_password_and_profile(auth, db):
    response = auth.signup()
    assert set(response.json()) == {"access", "user"}
    assert "password" not in response.json()["user"]
    assert db.scalar(select(User)).check_password(FIELDS["password"])
    cookie, raw = cookie_attrs(response, COOKIE)
    assert "httponly" in raw and "secure" in raw and "samesite=strict" in raw
    assert cookie["path"] == "/api/v1/auth/"
    assert "no-store" in response.headers["cache-control"]
    result = auth.client.patch("/api/v1/me/", json={"region": "US", "is_staff": True})
    assert result.json()["region"] == "US"
    db.expire_all()
    assert not db.scalar(select(User)).is_staff
    assert auth.client.get("/api/v1/me/").json()["email"] == "viewer@example.org"


def test_validation_messages_match_drf(auth):
    assert auth.post("signup", {}).json() == {name: ["This field is required."] for name in FIELDS}
    assert auth.post("signup", {**FIELDS, "region": "ZZ"}).json() == {"region": ['"ZZ" is not a valid choice.']}
    assert auth.post("signup", {**FIELDS, "password": "short"}).json() == {
        "password": ["This password is too short. It must contain at least 8 characters."]}


def test_bad_login_and_registration(auth):
    for invalid in [{"password": "1234"}, {"email": "bad"}, {"region": "ZZ"}]:
        assert auth.post("signup", {**FIELDS, **invalid}).status_code == 400
    auth.signup()
    duplicate = auth.post("signup", {**FIELDS, "username": "other", "email": "VIEWER@example.org"})
    assert duplicate.json() == {"email": ["This email is already registered."]}
    auth.post("logout")
    wrong = auth.post("login", {**FIELDS, "password": "wrong"})
    assert (wrong.status_code, wrong.json()) == (401, {"detail": "Incorrect username or password."})
    assert auth.post("login", FIELDS).status_code == 200


def test_refresh_replay_and_logout(auth, db):
    def use(value):
        csrf = auth.client.cookies.get("csrftoken")
        auth.client.cookies.clear()
        auth.client.cookies.set("csrftoken", csrf)
        auth.client.cookies.set(COOKIE, value, path="/api/v1/auth/")

    original = cookie_attrs(auth.signup(), COOKIE)[0].value
    rotated = auth.post("refresh")
    assert rotated.status_code == 200
    replacement = cookie_attrs(rotated, COOKIE)[0].value
    assert original != replacement
    use(original)
    assert auth.post("refresh").status_code == 401
    use(replacement)
    auth.client.headers["Authorization"] = "Bearer " + rotated.json()["access"]
    assert auth.client.get("/api/v1/me/").status_code == 200
    assert auth.post("logout").status_code == 204
    assert auth.client.get("/api/v1/me/").status_code == 401
    use(replacement)
    assert auth.post("refresh").status_code == 401
    assert db.scalar(select(func.count()).select_from(LoginSession)) == 0


def test_expired_session(auth, db):
    auth.signup()
    db.execute(update(LoginSession).values(expires_at=now() - timedelta(seconds=1)))
    db.commit()
    assert auth.post("refresh").status_code == 401
    assert auth.client.get("/api/v1/me/").status_code == 401


def test_auth_posts_require_csrf(client):
    for action in ("signup", "login", "refresh", "logout"):
        assert client.post(f"/api/v1/auth/{action}/", json=FIELDS).status_code == 403


def test_foreign_origin_is_rejected(auth):
    response = auth.client.post("/api/v1/auth/login/", json=FIELDS,
                                headers={"X-CSRFToken": auth.csrf, "Origin": "https://evil.example"})
    assert response.status_code == 403


def test_credentials_share_a_throttle(auth):
    for _ in range(10):
        assert auth.post("login").status_code == 400
    response = auth.post("signup", FIELDS)
    assert response.status_code == 429
    assert "Retry-After" in response.headers


def test_inactive_user_loses_access(auth, db):
    auth.signup()
    db.execute(update(User).values(is_active=False))
    db.commit()
    assert auth.client.get("/api/v1/me/").status_code == 401
    assert auth.post("refresh").status_code == 401


def test_password_change_revokes_access_and_refresh(auth, db):
    auth.signup()
    user = db.scalar(select(User))
    user.set_password("Another-Movie-1234!")
    db.commit()
    assert auth.client.get("/api/v1/me/").status_code == 401
    assert auth.post("refresh").status_code == 401


DJANGO_HASH = "pbkdf2_sha256$1000000$fixedsaltfortests12345$+azaYAH2GwWJSTWswIzst0JutTO+be0I6VRUpniL7kI="


def test_existing_django_password_hash_still_works(auth, db):
    # Generated by Django 5.2's make_password("Cliff.Light-8731!!") before the migration.
    from app.security import check_password, make_password
    assert check_password("Cliff.Light-8731!!", DJANGO_HASH)
    assert not check_password("wrong", DJANGO_HASH)
    assert make_password("Cliff.Light-8731!!").startswith("pbkdf2_sha256$1000000$")
    user = create_user(db, "legacy", "legacy@example.org")
    user.password = DJANGO_HASH
    db.commit()
    assert auth.post("login", {"username": "legacy", "password": "Cliff.Light-8731!!"}).status_code == 200


# --- Google sign-in ------------------------------------------------------------------------

CLIENT_ID = "test-client.apps.googleusercontent.com"


def id_token(**overrides):
    claims = {"iss": "https://accounts.google.com", "aud": CLIENT_ID, "exp": int(time.time()) + 300,
              "sub": "123", "email": "Viewer@Gmail.com", "email_verified": True, "given_name": "Vee"}
    claims.update(overrides)
    return jwt.encode(claims, "unused", algorithm="HS256")


@pytest.fixture
def google(monkeypatch, client):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", CLIENT_ID)
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", "secret")
    return client


def start(client, **params):
    response = client.get("/api/v1/auth/google/", params={"region": "US", "next": "/movies/5", **params},
                          follow_redirects=False)
    assert response.status_code == 302
    return urllib.parse.parse_qs(urllib.parse.urlparse(response.headers["location"]).query)


def callback(client, token, state=None, **params):
    query = start(client, **params)
    with mock.patch("app.routers.google.exchange_code", return_value={"id_token": token}):
        return client.get("/api/v1/auth/google/callback/",
                          params={"code": "abc", "state": state or query["state"][0]}, follow_redirects=False)


def test_google_redirects_with_client_id(google):
    query = start(google)
    assert query["client_id"] == [CLIENT_ID]
    assert query["redirect_uri"] == ["https://testserver/api/v1/auth/google/callback/"]
    assert "openid" in query["scope"][0]


def test_google_new_user_is_created_and_signed_in(google, db):
    response = callback(google, id_token())
    assert response.headers["location"] == "/favourites"
    user = db.scalar(select(User).where(User.email == "viewer@gmail.com"))
    assert (user.username, user.region) == ("viewer", "US")
    assert not user.has_usable_password()
    assert COOKIE in response.headers["set-cookie"]
    assert db.scalar(select(func.count()).select_from(LoginSession).where(LoginSession.user_id == user.id)) == 1


def test_google_existing_email_signs_in_to_that_account(google, db):
    existing = create_user(db, "viewer", "viewer@gmail.com", password="x")
    response = callback(google, id_token())
    assert response.headers["location"] == "/movies/5"
    assert db.scalar(select(func.count()).select_from(User)) == 1
    assert db.scalar(select(LoginSession.user_id)) == existing.id


def test_google_username_collision_gets_suffix(google, db):
    create_user(db, "viewer", "other@example.org", password="x")
    callback(google, id_token())
    assert db.scalar(select(User.username).where(User.email == "viewer@gmail.com")) == "viewer2"


@pytest.mark.parametrize("token,state", [
    (id_token(), "forged"), (id_token(aud="someone-else"), None), (id_token(email_verified=False), None),
])
def test_google_rejections(google, db, token, state):
    response = callback(google, token, state=state)
    assert "google_error" in response.headers["location"]
    assert COOKIE not in response.headers.get("set-cookie", "")
    assert db.scalar(select(func.count()).select_from(User)) == 0


def test_google_next_must_be_local_path(google, db):
    create_user(db, "v", "viewer@gmail.com", password="x")
    for unsafe in ("//evil.example", "https://evil.example"):
        assert callback(google, id_token(), next=unsafe).headers["location"] == "/profile"


def test_google_not_configured(client):
    response = client.get("/api/v1/auth/google/", follow_redirects=False)
    assert "google_error" in response.headers["location"]


# --- Health and docs -----------------------------------------------------------------------

def test_public_health_check(client):
    response = client.get("/api/v1/health/")
    assert (response.status_code, response.json()) == (200, {"status": "ok"})
    for header in ("x-content-type-options", "x-frame-options", "referrer-policy", "cross-origin-opener-policy"):
        assert header in response.headers


def test_database_failure_does_not_expose_details(client):
    with mock.patch.object(database.engine, "connect", side_effect=SQLAlchemyError("private")):
        response = client.get("/api/v1/health/")
    assert (response.status_code, response.json()) == (503, {"status": "unavailable"})


def test_public_docs_describe_health(client):
    assert client.get("/api/v1/docs/").status_code == 200
    assert "/api/v1/health/" in client.get("/api/v1/schema/").json()["paths"]


def test_unknown_host_is_rejected():
    from fastapi.testclient import TestClient
    from app.main import app
    assert TestClient(app, base_url="https://evil.example").get("/api/v1/health/").status_code == 400
