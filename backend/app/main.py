"""The Cinegrapher API: FastAPI application entry point.

Run with `uvicorn app.main:app`. Every route keeps the path, payload and status
codes of the earlier Django REST Framework API, so the frontend is unchanged.
"""
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import RedirectResponse

from .admin import mount_admin
from .config import settings
from .errors import APIError, api_error_handler, http_error_handler, validation_error_handler
from .routers import accounts, community, google, health, movies, recommendations

if settings.PRODUCTION:
    settings.check_production()


class SecurityHeaders:
    """The headers Django's SecurityMiddleware and clickjacking middleware sent,
    plus the HTTPS redirect and HSTS in production. Pure ASGI, so streaming and
    the admin's static files are unaffected."""

    def __init__(self, app, https_only=False):
        self.app = app
        self.https_only = https_only

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        if self.https_only and scope.get("scheme") != "https":
            host = dict(scope["headers"]).get(b"host", b"").decode("latin-1")
            target = f"https://{host}{scope.get('root_path', '')}{scope['path']}"
            if scope.get("query_string"):
                target += "?" + scope["query_string"].decode("latin-1")
            return await RedirectResponse(target, status_code=301)(scope, receive, send)

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                present = {name.lower() for name, _ in headers}
                extra = [
                    (b"x-content-type-options", b"nosniff"),
                    (b"referrer-policy", b"same-origin"),
                    (b"cross-origin-opener-policy", b"same-origin"),
                    (b"x-frame-options", b"DENY"),
                ]
                if self.https_only:
                    extra.append((b"strict-transport-security", b"max-age=31536000"))
                headers += [(name, value) for name, value in extra if name not in present]
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_headers)


def create_app() -> FastAPI:
    app = FastAPI(
        title="Cinegrapher API",
        version="1.0.0",
        description="Movie discovery, community activity and recommendations.",
        docs_url="/api/v1/docs/",
        openapi_url="/api/v1/schema/",
        redoc_url=None,
    )
    app.add_exception_handler(APIError, api_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(StarletteHTTPException, http_error_handler)

    # Order matters where paths overlap: /me/favourites/ before /me/{collection}/.
    for module in (accounts, google, recommendations, community, movies, health):
        app.include_router(module.router, prefix="/api/v1")

    mount_admin(app)

    hosts = list(settings.ALLOWED_HOSTS)
    if settings.DEBUG:
        hosts += ["localhost", "127.0.0.1", "[::1]", "testserver"]
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)
    app.add_middleware(SecurityHeaders, https_only=settings.PRODUCTION)

    return app


app = create_app()
