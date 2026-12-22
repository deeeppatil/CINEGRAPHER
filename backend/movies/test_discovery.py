import ssl
from datetime import timedelta
from io import BytesIO, StringIO
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from .models import Movie
from .providers.base import ProviderUnavailable
from .providers.tmdb_client import Client, TemporaryFailure


@override_settings(MOVIE_PROVIDER="demo")
class DiscoveryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=StringIO())
        cls.movie = Movie.objects.get(external_id="signal")

    def get(self, **kwargs):
        response = self.client.get("/api/v1/movies/", kwargs)
        self.assertEqual(response.status_code, 200)
        return [m["id"] for m in response.json()["results"]]

    def test_regions_do_not_fall_back_to_another_country(self):
        self.assertIn(self.movie.pk, self.get(listing="released", region="US"))
        self.assertNotIn(self.movie.pk, self.get(listing="released", region="IN"))
        self.assertIn(self.movie.pk, self.get(listing="upcoming", region="IN"))
        self.assertEqual(self.get(listing="upcoming", region="DE"), [])
        data = self.client.get(f"/api/v1/movies/{self.movie.pk}/?region=DE").json()
        self.assertIsNone(data["release_date"])

    def test_combined_filters_and_pagination(self):
        year = self.movie.releases.get(country="US").release_date.year
        params = dict(q="SIGNAL", language="en", genre="thriller", year=year,
                      actor="mira-shah", region="US")
        self.assertEqual(self.get(**params), [self.movie.pk])
        self.assertEqual(self.get(**params, page=2), [])
        params["actor"] = "ren-ito"
        self.assertEqual(self.get(**params), [])

    def test_discovery_options_and_details(self):
        self.assertTrue(self.client.get("/api/v1/regions/").json()["demo"])
        for name in ("genres", "languages"):
            self.assertTrue(self.client.get(f"/api/v1/{name}/").json())
        people = self.client.get("/api/v1/people/?q=Mira").json()
        self.assertEqual(people["results"][0]["id"], "mira-shah")
        url = f"/api/v1/movies/{self.movie.pk}/"
        detail = self.client.get(url).json()
        self.assertEqual(detail["directors"], ["Riya Vale"])
        self.assertEqual(detail["runtime_minutes"], 116)
        self.assertEqual(len(detail["cast"]), 3)
        self.assertIsNone(detail["trailer"])
        related = self.client.get(url + "similar/").json()["results"]
        self.assertTrue(related)
        self.assertNotIn(self.movie.pk, [m["id"] for m in related])

    def test_invalid_parameters_and_missing_films(self):
        for query in ["page=0", "page=501", "year=12", "region=ZZ", "listing=x", "language=english"]:
            self.assertEqual(self.client.get("/api/v1/movies/?" + query).status_code, 400)
        self.assertEqual(self.client.get("/api/v1/people/").status_code, 400)
        self.assertEqual(self.client.get("/api/v1/movies/999999/").status_code, 404)

    @override_settings(MOVIE_PROVIDER="auto", DEBUG=False, TMDB_READ_ACCESS_TOKEN="")
    def test_no_silent_demo_in_production(self):
        self.assertEqual(self.client.get("/api/v1/movies/").status_code, 503)


@override_settings(MOVIE_PROVIDER="tmdb", TMDB_READ_ACCESS_TOKEN="private-test-token")
class AdapterTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.row = {
            "id": 42, "title": "Ocean", "original_language": "en", "genre_ids": [9],
            "poster_path": "/poster.jpg", "release_date": "1990-01-01",
        }
        self.listing = {"results": [self.row, {"id": 8, "adult": True}], "total_pages": 3}
        self.genres = {"genres": [{"id": 9, "name": "Adventure"}]}
        self.today = timezone.localdate()
        self.releases = {"results": [{"iso_3166_1": "IN", "release_dates": [
            {"type": 1, "release_date": "1990-01-01"},
            {"type": 4, "release_date": str(self.today + timedelta(days=30))},
            {"type": 3, "release_date": self.today.isoformat() + "T00:00:00.000Z"},
        ]}]}

    @patch.object(Client, "get")
    def test_listing_and_detail_round_trip(self, get):
        get.side_effect = [self.listing, self.genres]
        page = self.client.get("/api/v1/movies/?listing=trending").json()
        get.assert_any_call("trending/movie/week", page=1)
        self.assertEqual(len(page["results"]), 1)
        self.assertTrue(page["has_next"])
        self.assertIsNone(page["results"][0]["release_date"])
        movie = Movie.objects.get(pk=page["results"][0]["id"])
        self.assertEqual(movie.external_id, "42")
        trailer = {"site": "YouTube", "type": "Trailer", "key": "abcdefghijk"}
        details = {
            **self.row, **self.genres, "release_dates": self.releases, "runtime": 111,
            "keywords": {"keywords": [{"id": 4, "name": "sea"}]},
            "videos": {"results": [trailer, {**trailer, "official": True, "key": "abcdefghij2"}]},
            "credits": {
                "crew": [{"id": 11, "name": "Alex", "job": "Director"}],
                "cast": [{"id": 12, "name": "Jules", "character": "Sam", "order": 0}],
            },
        }
        get.side_effect = [details, details]
        url = f"/api/v1/movies/{movie.pk}/"
        data = self.client.get(url + "?region=IN").json()
        self.assertEqual(data["release_date"], self.today.isoformat())
        self.assertEqual(data["trailer"], "abcdefghij2")
        self.assertEqual(data["directors"], ["Alex"])
        self.assertEqual(data["cast"][0]["character"], "Sam")
        self.assertIsNone(self.client.get(url + "?region=US").json()["release_date"])
        self.assertEqual(movie.releases.count(), 1)
        self.assertEqual(movie.credits.count(), 2)
        self.assertEqual(movie.keywords.get().name, "sea")
        self.assertEqual(movie.trailers.count(), 1)

    @patch.object(Client, "get")
    def test_search_intersects_actor_genre_language_year(self, get):
        get.side_effect = [self.listing, {"cast": [{"id": 42}]}, self.releases, self.genres]
        data = self.client.get("/api/v1/movies/", {
            "q": "Ocean", "actor": "12", "genre": "9", "language": "en",
            "year": self.today.year, "region": "IN",
        }).json()
        self.assertEqual(data["results"][0]["release_date"], str(self.today))
        get.assert_any_call("person/12/movie_credits")

    @patch.object(Client, "get")
    def test_upcoming_rechecks_first_public_release(self, get):
        get.side_effect = [self.listing, self.releases]
        data = self.client.get("/api/v1/movies/?listing=upcoming&region=IN").json()
        self.assertEqual(data["results"], [])
        self.assertEqual(get.call_args_list[0].kwargs["with_release_type"], "2|3|4|5|6")

    @patch("movies.providers.tmdb_client.build_opener")
    def test_server_auth_and_response_cache(self, opener):
        stream = BytesIO(b'{"genres":[]}')
        stream.headers = {"Cache-Control": "max-age=90000"}
        opener.return_value.open.return_value = stream
        with patch.object(cache, "set", wraps=cache.set) as write:
            for _ in range(2):
                response = self.client.get("/api/v1/genres/")
                self.assertEqual(response.json(), [])
            writes = [c for c in write.call_args_list if c.args[0].startswith("tmdb:")]
            self.assertEqual([c.kwargs["timeout"] for c in writes], [900])
        request = opener.return_value.open.call_args.args[0]
        self.assertNotIn("private-test-token", request.full_url)
        self.assertEqual(request.get_header("Authorization"), "Bearer private-test-token")
        self.assertEqual(opener.return_value.open.call_count, 1)

    @patch("movies.providers.tmdb_client.build_opener")
    def test_malformed_catalogue_is_not_cached(self, opener):
        bad = BytesIO(b'{"success":false}')
        good = BytesIO(b'{"results":[],"total_pages":0}')
        bad.headers = good.headers = {}
        opener.return_value.open.side_effect = [bad, good]
        self.assertEqual(self.client.get("/api/v1/movies/").status_code, 503)
        self.assertEqual(self.client.get("/api/v1/movies/").status_code, 200)

    @patch("movies.providers.tmdb_client.time.sleep")
    @patch("movies.providers.tmdb_client.build_opener")
    def test_connection_drop_retries_and_caches_only_success(self, opener, sleep):
        response = BytesIO(b'{"genres":[]}')
        response.headers = {}
        fetch = opener.return_value.open
        fetch.side_effect = [URLError(ssl.SSLEOFError()), HTTPError("url", 503, "", {}, None), response]
        client = Client("token")
        with self.assertRaises(TemporaryFailure):
            client.get("genre/movie/list")
        self.assertEqual(fetch.call_count, 2)
        fetch.side_effect = [URLError(ssl.SSLEOFError()), response]
        for _ in range(2):
            self.assertEqual(client.get("genre/movie/list"), {"genres": []})
        self.assertEqual(fetch.call_count, 4)
        self.assertEqual(sleep.call_count, 2)

    @patch("movies.providers.tmdb_client.build_opener")
    def test_no_retry_on_rejection_or_certificate_failure(self, opener):
        for error in [URLError(ssl.SSLCertVerificationError()), HTTPError("url", 429, "", {}, None),
                      HTTPError("url", 401, "", {}, None)]:
            fetch = opener.return_value.open
            fetch.reset_mock()
            fetch.side_effect = error
            with self.assertRaises(ProviderUnavailable) as failure:
                Client("token").get("genre/movie/list")
            self.assertNotIsInstance(failure.exception, TemporaryFailure)
            fetch.assert_called_once()

    @patch("movies.providers.tmdb_client.time.sleep")
    @patch("movies.providers.tmdb_client.build_opener")
    def test_no_store_and_no_error_leak(self, opener, sleep):
        stream = BytesIO(b'{"genres":[]}')
        stream.headers = {"Cache-Control": "no-store"}
        opener.return_value.open.side_effect = [
            stream, HTTPError("url", 401, "private-test-token", None, None),
        ]
        self.assertEqual(self.client.get("/api/v1/genres/").status_code, 200)
        response = self.client.get("/api/v1/genres/")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn(b"private-test-token", response.content)
        opener.return_value.open.side_effect = TimeoutError()
        with self.assertRaises(TemporaryFailure):
            Client("token").get("genre/movie/list")
        self.assertEqual(sleep.call_count, 4)

    def test_cleanup_keeps_references_and_removes_old_data(self):
        movie = Movie.objects.create(provider="tmdb", external_id="1", title="Old", language="en")
        movie.releases.create(country="IN", release_date=self.today)
        Movie.objects.filter(pk=movie.pk).update(refreshed_at=timezone.now() - timedelta(days=2))
        call_command("expire_catalogue")
        movie.refresh_from_db()
        self.assertEqual(movie.title, "")
        self.assertEqual(movie.external_id, "1")
        self.assertFalse(movie.releases.exists())
