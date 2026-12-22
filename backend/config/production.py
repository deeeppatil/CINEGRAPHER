"""Production settings for an HTTPS-terminating Render proxy."""
import os
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured

from .settings import *  # noqa: F403


if DEBUG:
    raise ImproperlyConfigured("Set DJANGO_DEBUG=false in production.")
if (len(SECRET_KEY) < 50 or len(SIMPLE_JWT["SIGNING_KEY"]) < 43
        or SECRET_KEY == SIMPLE_JWT["SIGNING_KEY"]
        or SIMPLE_JWT["SIGNING_KEY"].startswith("local-only-")):
    raise ImproperlyConfigured("Supply independent random Django and JWT signing keys.")
if DATABASES["default"]["ENGINE"] != "django.db.backends.postgresql":
    raise ImproperlyConfigured("DATABASE_URL must specify PostgreSQL.")
if MOVIE_PROVIDER not in ("auto", "tmdb", "demo") or (
    MOVIE_PROVIDER != "demo" and not TMDB_READ_ACCESS_TOKEN
):
    raise ImproperlyConfigured("Configure TMDB_READ_ACCESS_TOKEN or explicitly select demo mode.")

ALLOWED_HOSTS = [name.strip() for name in os.getenv("DJANGO_ALLOWED_HOSTS", "").split(",") if name.strip()]
if host := os.getenv("RENDER_EXTERNAL_HOSTNAME"):
    ALLOWED_HOSTS.append(host)
if not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS:
    raise ImproperlyConfigured("Configure the API hostname in DJANGO_ALLOWED_HOSTS.")
if not CSRF_TRUSTED_ORIGINS:
    raise ImproperlyConfigured("Set CSRF_TRUSTED_ORIGINS to your HTTPS frontend origin.")
for origin in CSRF_TRUSTED_ORIGINS:
    parsed = urlsplit(origin)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or "*" in origin or origin != f"https://{parsed.netloc}"):
        raise ImproperlyConfigured("Each CSRF origin must be an exact HTTPS origin without a path.")

# Only use these settings behind a proxy that sets X-Forwarded-Proto itself.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SECURE_HSTS_SECONDS = 31536000
# Enforce HTTPS on the API host only. No authority over unrelated subdomains
# or an operator's decision to join the permanent browser preload list.
SILENCED_SYSTEM_CHECKS = ["security.W005", "security.W021"]
SECURE_REFERRER_POLICY = "same-origin"
MIDDLEWARE = [MIDDLEWARE[0], "whitenoise.middleware.WhiteNoiseMiddleware", *MIDDLEWARE[1:]]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
DATABASES["default"].update(CONN_MAX_AGE=60, CONN_HEALTH_CHECKS=True)
REST_FRAMEWORK = {**REST_FRAMEWORK, "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"]}
