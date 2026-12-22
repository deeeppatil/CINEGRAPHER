"""Test setup: a separate cinegrapher_test database, wiped between tests.

Environment variables are fixed before the app is imported, so tests never
touch the development database, TMDB or Google.
"""
import os
from urllib.parse import urlsplit, urlunsplit

_url = urlsplit(os.environ.get("DATABASE_URL", "postgresql://cinegrapher@localhost:5432/cinegrapher"))
os.environ.update({
    "DATABASE_URL": urlunsplit(_url._replace(path="/cinegrapher_test")),
    "DJANGO_SECRET_KEY": "test-secret-key-" + "x" * 40,
    "JWT_SIGNING_KEY": "test-jwt-signing-key-" + "y" * 30,
    "DJANGO_DEBUG": "false",
    "DJANGO_ALLOWED_HOSTS": "testserver",
    "CSRF_TRUSTED_ORIGINS": "",
    "MOVIE_PROVIDER": "demo",
    "TMDB_READ_ACCESS_TOKEN": "",
    "GOOGLE_CLIENT_ID": "",
    "GOOGLE_CLIENT_SECRET": "",
    "GOOGLE_REDIRECT_URI": "",
    "METER_MIN_VOTES": "5",
    "APP_ENV": "",
})

import psycopg  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.db import database_url  # noqa: E402

# Create the test database on first use.
_admin = urlunsplit(_url._replace(path="/postgres"))
with psycopg.connect(_admin.replace("postgresql+psycopg://", "postgresql://"), autocommit=True) as conn:
    if not conn.execute("SELECT 1 FROM pg_database WHERE datname = 'cinegrapher_test'").fetchone():
        conn.execute("CREATE DATABASE cinegrapher_test")

from app import cli  # noqa: E402
from app.cache import cache, throttle_store  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402
from app.routers.accounts import start_session  # noqa: E402
from app.security import make_password  # noqa: E402

assert database_url(os.environ["DATABASE_URL"]).endswith("/cinegrapher_test")

# The Django permission tables the admin reads, as they exist in migrated databases.
DJANGO_AUTH = """
CREATE TABLE IF NOT EXISTS django_content_type (id serial PRIMARY KEY, app_label varchar(100), model varchar(100));
CREATE TABLE IF NOT EXISTS auth_permission (id serial PRIMARY KEY, name varchar(255),
    content_type_id integer REFERENCES django_content_type(id), codename varchar(100));
CREATE TABLE IF NOT EXISTS auth_group (id serial PRIMARY KEY, name varchar(150));
CREATE TABLE IF NOT EXISTS auth_group_permissions (id bigserial PRIMARY KEY, group_id integer, permission_id integer);
CREATE TABLE IF NOT EXISTS accounts_user_groups (id bigserial PRIMARY KEY, user_id bigint, group_id integer);
CREATE TABLE IF NOT EXISTS accounts_user_user_permissions (id bigserial PRIMARY KEY, user_id bigint, permission_id integer);
"""

Base.metadata.create_all(engine)
with engine.begin() as connection:
    for statement in DJANGO_AUTH.strip().split(";\n"):
        connection.execute(text(statement))

TABLES = ", ".join([t.name for t in Base.metadata.sorted_tables] + [
    "accounts_user_user_permissions", "accounts_user_groups", "auth_group_permissions",
    "auth_permission", "auth_group", "django_content_type"])


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))
    cache.clear()
    throttle_store.clear()
    for name in ("MOVIE_PROVIDER", "TMDB_READ_ACCESS_TOKEN", "DEBUG", "METER_MIN_VOTES",
                 "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REDIRECT_URI"):
        monkeypatch.setattr(settings, name, getattr(settings, name))
    yield
    cache.clear()


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


def make_client():
    return TestClient(app, base_url="https://testserver", headers={"Origin": "https://testserver"})


@pytest.fixture
def client():
    return make_client()


def create_user(db, username, email, region="IN", password=None, **extra):
    user = User(username=username, email=email.lower(), region=region,
                password=make_password(password), **extra)
    db.add(user)
    db.commit()
    return user


def sign_in(client, db, user):
    """The FastAPI counterpart of DRF's force_authenticate: a live session's access token."""
    refresh = start_session(db, user)
    db.commit()
    client.headers["Authorization"] = f"Bearer {refresh.access_token}"
    return client


def sign_out(client):
    client.headers.pop("Authorization", None)
    return client


@pytest.fixture
def seeded():
    cli.seed_demo(out=lambda *_: None)
