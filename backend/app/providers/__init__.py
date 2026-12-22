from sqlalchemy.orm import Session

from ..config import settings
from .base import ProviderUnavailable


def expire_catalogues(db: Session):
    # Expire inactive providers too, even after a switch to offline mode.
    from .tmdb import expire_metadata

    expire_metadata(db)


def get_provider(db: Session):
    from .demo import DemoProvider
    from .tmdb import TMDBProvider

    mode = settings.MOVIE_PROVIDER
    token = settings.TMDB_READ_ACCESS_TOKEN
    if mode == "auto":
        mode = "tmdb" if token or not settings.DEBUG else "demo"
    if mode == "demo":
        return DemoProvider(db)
    if mode == "tmdb" and token:
        return TMDBProvider(token, db)
    raise ProviderUnavailable("Movie provider is not configured.")


def provider_name():
    """The active catalogue's name without building a provider (used for scoping queries)."""
    mode = settings.MOVIE_PROVIDER
    if mode == "auto":
        mode = "tmdb" if settings.TMDB_READ_ACCESS_TOKEN or not settings.DEBUG else "demo"
    return mode
