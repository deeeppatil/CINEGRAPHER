"""Settings read from the environment (and the project-root .env file).

Variable names are unchanged from the Django version so existing .env files,
Compose and Render configuration keep working.
"""
import os
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR.parent / ".env")


class ImproperlyConfigured(RuntimeError):
    pass


def _list(name, default=""):
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


def _min_votes():
    try:
        value = int(os.getenv("METER_MIN_VOTES", "5"))
        if value < 1:
            raise ValueError
    except ValueError as exc:
        raise ImproperlyConfigured("METER_MIN_VOTES must be a positive integer.") from exc
    return value


@dataclass
class Settings:
    SECRET_KEY: str = field(default_factory=lambda: os.environ["DJANGO_SECRET_KEY"])
    JWT_SIGNING_KEY: str = field(default_factory=lambda: os.environ["JWT_SIGNING_KEY"])
    DEBUG: bool = field(default_factory=lambda: os.getenv("DJANGO_DEBUG", "false").lower() == "true")
    ALLOWED_HOSTS: list = field(default_factory=lambda: _list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1"))
    CSRF_TRUSTED_ORIGINS: list = field(default_factory=lambda: _list("CSRF_TRUSTED_ORIGINS"))
    DATABASE_URL: str = field(default_factory=lambda: os.environ["DATABASE_URL"])
    TMDB_READ_ACCESS_TOKEN: str = field(default_factory=lambda: os.getenv("TMDB_READ_ACCESS_TOKEN", "").strip())
    MOVIE_PROVIDER: str = field(default_factory=lambda: os.getenv("MOVIE_PROVIDER", "auto"))
    GOOGLE_CLIENT_ID: str = field(default_factory=lambda: os.getenv("GOOGLE_CLIENT_ID", "").strip())
    GOOGLE_CLIENT_SECRET: str = field(default_factory=lambda: os.getenv("GOOGLE_CLIENT_SECRET", "").strip())
    # Optional: pin the OAuth redirect URI; otherwise it is built from the request host.
    GOOGLE_REDIRECT_URI: str = field(default_factory=lambda: os.getenv("GOOGLE_REDIRECT_URI", "").strip())
    METER_MIN_VOTES: int = field(default_factory=_min_votes)
    PRODUCTION: bool = field(default_factory=lambda: os.getenv("APP_ENV", "").lower() == "production")

    ACCESS_TOKEN_LIFETIME: timedelta = timedelta(minutes=5)
    REFRESH_TOKEN_LIFETIME: timedelta = timedelta(days=7)
    PAGE_SIZE: int = 20
    THROTTLE_RATES: dict = field(default_factory=lambda: {
        "anon": (120, 60), "user": (300, 60), "credentials": (10, 60), "session": (60, 60),
    })

    def check_production(self):
        """The same guarantees the Django production settings enforced at startup."""
        if self.DEBUG:
            raise ImproperlyConfigured("Set DJANGO_DEBUG=false in production.")
        if (len(self.SECRET_KEY) < 50 or len(self.JWT_SIGNING_KEY) < 43
                or self.SECRET_KEY == self.JWT_SIGNING_KEY or self.JWT_SIGNING_KEY.startswith("local-only-")):
            raise ImproperlyConfigured("Supply independent random secret and JWT signing keys.")
        if not self.DATABASE_URL.startswith(("postgres://", "postgresql://", "postgresql+psycopg://")):
            raise ImproperlyConfigured("DATABASE_URL must specify PostgreSQL.")
        if self.MOVIE_PROVIDER not in ("auto", "tmdb", "demo") or (
            self.MOVIE_PROVIDER != "demo" and not self.TMDB_READ_ACCESS_TOKEN
        ):
            raise ImproperlyConfigured("Configure TMDB_READ_ACCESS_TOKEN or explicitly select demo mode.")
        if host := os.getenv("RENDER_EXTERNAL_HOSTNAME"):
            self.ALLOWED_HOSTS.append(host)
        if not self.ALLOWED_HOSTS or "*" in self.ALLOWED_HOSTS:
            raise ImproperlyConfigured("Configure the API hostname in DJANGO_ALLOWED_HOSTS.")
        if not self.CSRF_TRUSTED_ORIGINS:
            raise ImproperlyConfigured("Set CSRF_TRUSTED_ORIGINS to your HTTPS frontend origin.")
        for origin in self.CSRF_TRUSTED_ORIGINS:
            if not origin.startswith("https://") or origin.count("/") != 2 or "*" in origin or "@" in origin:
                raise ImproperlyConfigured("Each CSRF origin must be an exact HTTPS origin without a path.")


settings = Settings()
