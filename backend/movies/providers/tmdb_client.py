import hashlib
import json
import ssl
import time
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from django.core.cache import cache
from rest_framework.exceptions import NotFound

from .base import ProviderUnavailable

TTL_SECONDS = 900
REQUEST_SECONDS = 6


class TemporaryFailure(ProviderUnavailable):
    """A connection or upstream availability problem, distinct from rejected credentials."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Client:
    def __init__(self, token):
        self.token = token

    def _read(self, request):
        # A dropped TLS handshake is often brief. Share one time budget across
        # all attempts, even when a slow server is accepting connections.
        deadline = time.monotonic() + REQUEST_SECONDS
        opener = build_opener(NoRedirect())
        for attempt in range(5):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                with opener.open(request, timeout=remaining) as response:
                    return json.load(response), response.headers
            except HTTPError as exc:
                exc.close()
                if exc.code == 404:
                    raise NotFound("Film not found.") from None
                if exc.code not in (502, 503, 504):
                    raise ProviderUnavailable() from None
                if attempt >= 1 or (exc.headers and exc.headers.get("Retry-After")):
                    break
            except (URLError, OSError, HTTPException) as exc:
                cause = getattr(exc, "reason", exc)
                if isinstance(cause, ssl.SSLCertVerificationError):
                    raise ProviderUnavailable() from None
            except ValueError:
                raise ProviderUnavailable() from None
            delay = 0.1 * 2 ** attempt
            if attempt == 4 or time.monotonic() + delay >= deadline:
                break
            time.sleep(delay)
        raise TemporaryFailure()

    def get(self, path, **params):
        url = "https://api.themoviedb.org/3/" + path
        if params:
            url += "?" + urlencode(sorted(params.items()))
        key = "tmdb:" + hashlib.sha256(url.encode()).hexdigest()
        data = cache.get(key)
        if data is not None:
            return data
        request = Request(url, headers={
            "Authorization": f"Bearer {self.token}", "Accept": "application/json",
        })
        data, headers = self._read(request)
        control = headers.get("Cache-Control", "").lower()
        ttl = TTL_SECONDS
        try:
            for item in control.split(","):
                directive, _, value = item.strip().partition("=")
                if directive in ("no-cache", "no-store", "private"):
                    ttl = 0
                elif directive in ("max-age", "s-maxage"):
                    ttl = min(ttl, int(value.strip('"')))
            ttl -= max(0, int(headers.get("Age", 0)))
        except ValueError:
            ttl = 0
        if path == "configuration/languages":
            valid = isinstance(data, list)
        elif path == "genre/movie/list":
            valid = isinstance(data, dict) and isinstance(data.get("genres"), list)
        elif path.endswith("/movie_credits"):
            valid = isinstance(data, dict) and isinstance(data.get("cast"), list)
        elif path.endswith("/release_dates"):
            valid = isinstance(data, dict) and isinstance(data.get("results"), list)
        elif "append_to_response" in params:
            valid = isinstance(data, dict) and all(
                isinstance(data.get(key), dict) for key in params["append_to_response"].split(",")
            )
        elif path.startswith("movie/") and path.count("/") == 1:
            valid = isinstance(data, dict) and str(data.get("id")) == path.split("/")[1]
        else:
            valid = (isinstance(data, dict) and isinstance(data.get("results"), list)
                     and isinstance(data.get("total_pages"), int))
        if not valid:
            raise ProviderUnavailable()
        if ttl > 0:
            cache.set(key, data, timeout=ttl)
        return data
