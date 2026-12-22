from django.conf import settings

from .base import MovieProvider, ProviderUnavailable


def expire_catalogues():
    # Expire inactive providers too, even after a switch to offline mode.
    from .tmdb import expire_metadata

    expire_metadata()


def get_provider() -> MovieProvider:
    from .demo import DemoProvider
    from .tmdb import TMDBProvider

    mode = settings.MOVIE_PROVIDER
    token = settings.TMDB_READ_ACCESS_TOKEN
    if mode == "auto":
        mode = "tmdb" if token or not settings.DEBUG else "demo"
    if mode == "demo":
        return DemoProvider()
    if mode == "tmdb" and token:
        return TMDBProvider(token)
    raise ProviderUnavailable("Movie provider is not configured.")
