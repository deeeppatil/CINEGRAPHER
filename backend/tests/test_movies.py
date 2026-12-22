import ssl
from datetime import timedelta
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError, URLError

import pytest
from sqlalchemy import func, select, update

from app import cli
from app.cache import cache
from app.config import settings
from app.db import now, today
from app.models import Credit, Movie, MovieRelease, Trailer
from app.providers.base import ProviderUnavailable
from app.providers.tmdb import TMDBProvider
from app.providers.tmdb_client import Client, TemporaryFailure


# --- Demo catalogue ------------------------------------------------------------------------

@pytest.fixture
def signal(db, seeded):
    return db.scalar(select(Movie).where(Movie.external_id == "signal"))


def ids(client, **params):
    response = client.get("/api/v1/movies/", params=params)
    assert response.status_code == 200, response.text
    return [m["id"] for m in response.json()["results"]]


def test_regions_do_not_fall_back_to_another_country(client, signal):
    assert signal.id in ids(client, listing="released", region="US")
    assert signal.id not in ids(client, listing="released", region="IN")
    assert signal.id in ids(client, listing="upcoming", region="IN")
    assert ids(client, listing="upcoming", region="DE") == []
    assert client.get(f"/api/v1/movies/{signal.id}/?region=DE").json()["release_date"] is None


def test_combined_filters_and_pagination(client, signal):
    year = next(r.release_date.year for r in signal.releases if r.country == "US")
    params = dict(q="SIGNAL", language="en", genre="thriller", year=year, actor="mira-shah", region="US")
    assert ids(client, **params) == [signal.id]
    assert ids(client, **params, page=2) == []
    assert ids(client, **{**params, "actor": "ren-ito"}) == []


def test_discovery_options_and_details(client, signal):
    assert client.get("/api/v1/regions/").json()["demo"]
    for name in ("genres", "languages"):
        assert client.get(f"/api/v1/{name}/").json()
    assert client.get("/api/v1/people/?q=Mira").json()["results"][0]["id"] == "mira-shah"
    url = f"/api/v1/movies/{signal.id}/"
    detail = client.get(url).json()
    assert detail["directors"] == ["Riya Vale"]
    assert detail["runtime_minutes"] == 116
    assert len(detail["cast"]) == 3
    assert detail["trailer"] is None
    related = client.get(url + "similar/").json()["results"]
    assert related and signal.id not in [m["id"] for m in related]


def test_invalid_parameters_and_missing_films(client, seeded):
    for query in ["page=0", "page=501", "year=12", "region=ZZ", "listing=x", "language=english"]:
        assert client.get("/api/v1/movies/?" + query).status_code == 400, query
    assert client.get("/api/v1/people/").json() == {"q": ["This field is required."]}
    assert client.get("/api/v1/movies/999999/").status_code == 404


def test_no_silent_demo_in_production(client, monkeypatch):
    monkeypatch.setattr(settings, "MOVIE_PROVIDER", "auto")
    monkeypatch.setattr(settings, "DEBUG", False)
    monkeypatch.setattr(settings, "TMDB_READ_ACCESS_TOKEN", "")
    assert client.get("/api/v1/movies/").status_code == 503


# --- TMDB adapter --------------------------------------------------------------------------

@pytest.fixture
def tmdb(monkeypatch):
    monkeypatch.setattr(settings, "MOVIE_PROVIDER", "tmdb")
    monkeypatch.setattr(settings, "TMDB_READ_ACCESS_TOKEN", "private-test-token")
    row = {"id": 42, "title": "Ocean", "original_language": "en", "genre_ids": [9],
           "poster_path": "/poster.jpg", "release_date": "1990-01-01"}
    return {
        "row": row,
        "listing": {"results": [row, {"id": 8, "adult": True}], "total_pages": 3},
        "genres": {"genres": [{"id": 9, "name": "Adventure"}]},
        "releases": {"results": [{"iso_3166_1": "IN", "release_dates": [
            {"type": 1, "release_date": "1990-01-01"},
            {"type": 4, "release_date": str(today() + timedelta(days=30))},
            {"type": 3, "release_date": today().isoformat() + "T00:00:00.000Z"},
        ]}]},
    }


def response(body, headers=None):
    stream = BytesIO(body)
    stream.headers = headers or {}
    return stream


def test_listing_and_detail_round_trip(client, db, tmdb):
    with patch.object(Client, "get") as get:
        get.side_effect = [tmdb["listing"], tmdb["genres"]]
        page = client.get("/api/v1/movies/?listing=trending").json()
        get.assert_any_call("trending/movie/week", page=1)
        assert len(page["results"]) == 1 and page["has_next"]
        assert page["results"][0]["release_date"] is None
        movie = db.get(Movie, page["results"][0]["id"])
        assert movie.external_id == "42"
        trailer = {"site": "YouTube", "type": "Trailer", "key": "abcdefghijk"}
        details = {
            **tmdb["row"], **tmdb["genres"], "release_dates": tmdb["releases"], "runtime": 111,
            "keywords": {"keywords": [{"id": 4, "name": "sea"}]},
            "videos": {"results": [trailer, {**trailer, "official": True, "key": "abcdefghij2"}]},
            "credits": {"crew": [{"id": 11, "name": "Alex", "job": "Director"}],
                        "cast": [{"id": 12, "name": "Jules", "character": "Sam", "order": 0}]},
        }
        get.side_effect = [details, details]
        url = f"/api/v1/movies/{movie.id}/"
        data = client.get(url + "?region=IN").json()
        assert client.get(url + "?region=US").json()["release_date"] is None
    assert data["release_date"] == today().isoformat()
    assert data["trailer"] == "abcdefghij2"
    assert data["directors"] == ["Alex"]
    assert data["cast"][0]["character"] == "Sam"
    db.expire_all()
    movie = db.get(Movie, movie.id)
    assert (len(movie.releases), len(movie.credits), len(movie.trailers)) == (1, 2, 1)
    assert [k.name for k in movie.keywords] == ["sea"]


def test_search_intersects_actor_genre_language_year(client, tmdb):
    with patch.object(Client, "get") as get:
        get.side_effect = [tmdb["listing"], {"cast": [{"id": 42}]}, tmdb["releases"], tmdb["genres"]]
        data = client.get("/api/v1/movies/", params={
            "q": "Ocean", "actor": "12", "genre": "9", "language": "en", "year": today().year, "region": "IN",
        }).json()
        get.assert_any_call("person/12/movie_credits")
    assert data["results"][0]["release_date"] == str(today())


def test_upcoming_rechecks_first_public_release(client, tmdb):
    with patch.object(Client, "get") as get:
        get.side_effect = [tmdb["listing"], tmdb["releases"]]
        assert client.get("/api/v1/movies/?listing=upcoming&region=IN").json()["results"] == []
        assert get.call_args_list[0].kwargs["with_release_type"] == "2|3|4|5|6"


def test_server_auth_and_response_cache(client, tmdb):
    with patch("app.providers.tmdb_client.build_opener") as opener, \
            patch.object(cache, "set", wraps=cache.set) as write:
        opener.return_value.open.return_value = response(b'{"genres":[]}', {"Cache-Control": "max-age=90000"})
        for _ in range(2):
            assert client.get("/api/v1/genres/").json() == []
        writes = [c for c in write.call_args_list if c.args[0].startswith("tmdb:")]
        assert [c.kwargs["timeout"] for c in writes] == [900]
        request = opener.return_value.open.call_args.args[0]
        assert "private-test-token" not in request.full_url
        assert request.get_header("Authorization") == "Bearer private-test-token"
        assert opener.return_value.open.call_count == 1


def test_malformed_catalogue_is_not_cached(client, tmdb):
    with patch("app.providers.tmdb_client.build_opener") as opener:
        opener.return_value.open.side_effect = [response(b'{"success":false}'),
                                                response(b'{"results":[],"total_pages":0}')]
        assert client.get("/api/v1/movies/").status_code == 503
        assert client.get("/api/v1/movies/").status_code == 200


def test_connection_drop_retries_and_caches_only_success():
    with patch("app.providers.tmdb_client.time.sleep") as sleep, \
            patch("app.providers.tmdb_client.build_opener") as opener:
        fetch = opener.return_value.open
        fetch.side_effect = [URLError(ssl.SSLEOFError()), HTTPError("url", 503, "", {}, None),
                             response(b'{"genres":[]}')]
        client = Client("token")
        with pytest.raises(TemporaryFailure):
            client.get("genre/movie/list")
        assert fetch.call_count == 2
        fetch.side_effect = [URLError(ssl.SSLEOFError()), response(b'{"genres":[]}')]
        for _ in range(2):
            assert client.get("genre/movie/list") == {"genres": []}
        assert (fetch.call_count, sleep.call_count) == (4, 2)


def test_no_retry_on_rejection_or_certificate_failure():
    with patch("app.providers.tmdb_client.build_opener") as opener:
        for error in [URLError(ssl.SSLCertVerificationError()), HTTPError("url", 429, "", {}, None),
                      HTTPError("url", 401, "", {}, None)]:
            fetch = opener.return_value.open
            fetch.reset_mock()
            fetch.side_effect = error
            with pytest.raises(ProviderUnavailable) as failure:
                Client("token").get("genre/movie/list")
            assert not isinstance(failure.value, TemporaryFailure)
            fetch.assert_called_once()


def test_no_store_and_no_error_leak(client, tmdb):
    with patch("app.providers.tmdb_client.time.sleep") as sleep, \
            patch("app.providers.tmdb_client.build_opener") as opener:
        opener.return_value.open.side_effect = [
            response(b'{"genres":[]}', {"Cache-Control": "no-store"}),
            HTTPError("url", 401, "private-test-token", None, None),
        ]
        assert client.get("/api/v1/genres/").status_code == 200
        failed = client.get("/api/v1/genres/")
        assert failed.status_code == 503 and b"private-test-token" not in failed.content
        opener.return_value.open.side_effect = TimeoutError()
        with pytest.raises(TemporaryFailure):
            Client("token").get("genre/movie/list")
        assert sleep.call_count == 4


def test_cleanup_keeps_references_and_removes_old_data(db):
    movie = Movie(provider="tmdb", external_id="1", title="Old", language="en")
    db.add(movie)
    db.flush()
    db.add(MovieRelease(movie_id=movie.id, country="IN", release_date=today()))
    db.commit()
    db.execute(update(Movie).values(refreshed_at=now() - timedelta(days=2)))
    db.commit()
    cli.expire_catalogue()
    db.expire_all()
    movie = db.get(Movie, movie.id)
    assert (movie.title, movie.external_id, movie.releases) == ("", "1", [])


# --- 24-item grid pages --------------------------------------------------------------------

def tmdb_page(page, total_pages=10):
    start = (page - 1) * 20
    return {"results": [{"id": i} for i in range(start, start + 20)],
            "total_pages": total_pages, "total_results": total_pages * 20}


@pytest.fixture
def provider(db):
    return TMDBProvider("token", db)


def test_pages_hold_24_items_without_gaps_or_repeats(provider):
    with patch.object(Client, "get", side_effect=lambda path, page, **_: tmdb_page(page)):
        seen = []
        for page in range(1, 6):
            rows = provider._grid_page("trending/movie/week", page)["results"]
            assert len(rows) == 24
            seen += [r["id"] for r in rows]
        assert seen == list(range(120))
        assert provider._grid_page("x", 1)["total_pages"] == 9  # 200 items / 24


def test_duplicates_and_videos_are_replaced(provider):
    def fake(path, page, **_):
        data = tmdb_page(page)
        if page == 1:
            data["results"][3] = {"id": 999, "video": True}
        if page == 2:
            data["results"][0] = {"id": 5}
        return data

    with patch.object(Client, "get", side_effect=fake):
        found = [r["id"] for r in provider._grid_page("x", 1)["results"]]
    assert len(found) == len(set(found)) == 24 and 999 not in found


def test_short_tmdb_page_is_last(provider):
    with patch.object(Client, "get") as get:
        get.return_value = {"results": [{"id": 1}, {"id": 2}], "total_pages": 1, "total_results": 2}
        assert len(provider._grid_page("x", 1)["results"]) == 2
        get.assert_called_once()
