import json
from copy import deepcopy
from datetime import date, timedelta
from io import StringIO
from unittest.mock import Mock, patch

from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from community.models import WatchedEntry
from movies.models import Genre, Movie, MovieRelease
from movies.providers.tmdb_client import TemporaryFailure
from .moods import PROFILES, load_profiles, match_movie


@override_settings(MOVIE_PROVIDER="demo")
class MoodTests(TestCase):
    url = "/api/v1/recommendations/mood/"

    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=StringIO())
        cls.films = {movie.external_id: movie for movie in Movie.objects.filter(provider="demo")}

    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def picks(self, mood="happy", **params):
        response = self.client.get(self.url, {"mood": mood, **params})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertIn("no-store", response["Cache-Control"])
        return response.json()

    def test_all_moods_return_explanations_and_change_to_another_profile(self):
        for mood, profile in PROFILES.items():
            with self.subTest(mood=mood):
                same = self.picks(mood)
                self.assertEqual(same["target"], mood)
                self.assertEqual(same["mode"], "match")
                self.assertTrue(same["results"])
                self.assertTrue(all(r["reason"].strip() for r in same["results"]))
                changed = self.picks(mood, mode="change")
                self.assertNotEqual(changed["target"], mood)
                self.assertEqual(changed["target"], profile["change_to"])
                self.assertEqual(changed["results"], self.picks(profile["change_to"])["results"])

    def test_weights_and_keyword_explanations(self):
        movie = self.films["june"]
        profile = {"genres": {"adventure": 3, "comedy": 5}, "keywords": {"road trip": 4},
                   "aim": "fun"}
        result = match_movie(movie, profile)
        self.assertEqual(result.score, 12)
        self.assertIn("road trip", result.reason)
        self.assertIsNone(match_movie(self.films["night"], profile))
        profile["genres"] = {}
        self.assertEqual(match_movie(movie, profile).score, 4)

    def test_invalid_profile_weights_and_destinations_fail_early(self):
        for change in [{"genres": {"drama": -1}}, {"keywords": {}}, {"change_to": "happy"},
                       {"change_to": "unknown"}, {"reasons": {"unknown": "Invalid"}}]:
            profiles = deepcopy(PROFILES)
            profiles["happy"].update(change)
            file = Mock()
            file.read_text.return_value = json.dumps(profiles)
            with self.assertRaises(ImproperlyConfigured):
                load_profiles(file)

    def test_specific_matches_follow_mood_and_mode(self):
        happy = self.picks("sad", mode="change")["results"]
        self.assertEqual(happy[0]["title"], "Borrowed June")
        self.assertIn("road trip", happy[0]["reason"])
        self.assertNotIn("Orbit Zero", [r["title"] for r in happy])
        self.assertEqual(self.picks("scared")["results"][0]["title"], "The Hollow")
        self.assertEqual(self.picks("excited")["results"][0]["title"], "Night Run")

    def test_language_and_time_are_combined_with_inclusive_limit(self):
        results = self.picks("excited", language="ja", max_minutes=108)["results"]
        self.assertEqual([row["title"] for row in results], ["Night Run"])
        self.assertEqual(self.picks("excited", language="ja", max_minutes=107)["results"], [])
        Movie.objects.filter(pk=self.films["night"].pk).update(runtime_minutes=None)
        self.assertEqual(self.picks("excited", language="ja", max_minutes=108)["results"], [])

    def test_era_uses_local_release_and_excludes_unknown_dates(self):
        dates = MovieRelease.objects.filter(movie=self.films["june"])
        dates.filter(country="IN").update(release_date=date(1999, 12, 31))
        dates.filter(country="US").update(release_date=date(2000, 1, 1))
        for region, era, count in [("IN", "1990s", 1), ("US", "1990s", 0),
                                   ("US", "2000s", 1), ("GB", "2000s", 0)]:
            data = self.picks(language="ta", era=era, region=region)
            self.assertEqual(len(data["results"]), count)
        dates.filter(country="IN").update(release_date=date(1979, 12, 31))
        self.assertEqual(len(self.picks(language="ta", era="before-1980")["results"]), 1)

    def test_personal_exclusions_and_account_region(self):
        account = User.objects.create_user("viewer", "viewer@example.org", region="US")
        WatchedEntry.objects.create(user=account, movie=self.films["june"])
        self.assertTrue(self.picks(language="ta")["results"])
        self.client.force_authenticate(account)
        self.assertFalse(self.picks(language="ta")["results"])
        night = self.films["night"]
        release = night.releases.get(country="US").release_date
        result = self.picks("excited", language="ja")["results"][0]
        self.assertEqual(result["release_date"], release.isoformat())

    def test_rejects_invalid_params(self):
        self.assertEqual(self.client.get(self.url).status_code, 400)
        for key, value in [("mood", "unknown"), ("mode", "anything"), ("era", "yesterday"),
                           ("max_minutes", 0), ("max_minutes", 1441), ("language", "eng"),
                           ("page", -1), ("region", "XX")]:
            with self.subTest(key=key):
                params = {"mood": "happy", key: value}
                self.assertEqual(self.client.get(self.url, params).status_code, 400)

    def test_pagination_is_stable(self):
        comedy = self.films["june"].genres.get(name="Comedy")
        for n in range(13):
            movie = Movie.objects.create(provider="demo", external_id=f"fun{n}", title=f"Fun {n}",
                                         language="de")
            movie.genres.add(comedy)
        first, last = [self.picks(language="de", page=p) for p in (1, 2)]
        self.assertTrue(first["has_next"])
        self.assertFalse(last["has_next"])
        self.assertEqual(len(first["results"]), 12)
        self.assertEqual(last["results"][0]["title"], "Fun 12")
        self.assertEqual(len({r["id"] for r in first["results"] + last["results"]}), 13)

    @override_settings(MOVIE_PROVIDER="tmdb", TMDB_READ_ACCESS_TOKEN="fixture")
    @patch("movies.providers.tmdb_client.Client.get")
    def test_one_dropped_detail_keeps_other_matches_and_retry_recovers(self, get):
        genre = {"id": 35, "name": "Comedy"}
        rows = [{"id": n, "title": f"Comedy {n}", "genre_ids": [35]} for n in (1, 2)]
        offline = {"movie/1"}

        def fetch(path, **kwargs):
            if path == "genre/movie/list":
                return {"genres": [genre]}
            if path == "discover/movie":
                return {"results": rows, "total_pages": 1}
            if path in offline:
                raise TemporaryFailure()
            return {**rows[int(path[-1]) - 1], "genres": [genre]}

        get.side_effect = fetch
        first = self.picks()
        self.assertTrue(first["partial"])
        self.assertEqual([m["title"] for m in first["results"]], ["Comedy 2"])
        offline.clear()
        second = self.picks()
        self.assertFalse(second["partial"])
        self.assertCountEqual([m["title"] for m in second["results"]], ["Comedy 1", "Comedy 2"])
        self.assertEqual(sum(c.args[0] == "movie/2" for c in get.call_args_list), 1)

    @override_settings(MOVIE_PROVIDER="tmdb", TMDB_READ_ACCESS_TOKEN="fixture")
    @patch("movies.providers.tmdb_client.Client.get", side_effect=TemporaryFailure)
    def test_discovery_outage_uses_only_recent_matching_live_records(self, get):
        movie = Movie.objects.create(provider="tmdb", external_id="4", title="Live title",
                                     language="hi", runtime_minutes=90)
        movie.genres.add(Genre.objects.create(provider="tmdb", external_id="35", name="Comedy"))
        result = self.picks(language="hi", max_minutes=90)
        self.assertTrue(result["partial"])
        self.assertEqual([m["title"] for m in result["results"]], ["Live title"])
        for filters in [{"language": "fr"}, {"max_minutes": 80}, {"era": "1990s"}]:
            response = self.client.get(self.url, {"mood": "happy", **filters})
            self.assertEqual(response.status_code, 503)
        Movie.objects.filter(pk=movie.pk).update(refreshed_at=timezone.now() - timedelta(hours=1))
        self.assertEqual(self.client.get(self.url, {"mood": "happy"}).status_code, 503)

    @override_settings(MOVIE_PROVIDER="tmdb", TMDB_READ_ACCESS_TOKEN="fixture")
    @patch("movies.providers.tmdb_client.Client.get")
    def test_tmdb_narrows_discovery_and_checks_normalized_details(self, get):
        genres = [{"id": 35, "name": "Comedy"}, {"id": 80, "name": "Crime"}]
        rows = [{"id": i, "title": f"Film {i}", "original_language": "fr",
                 "genre_ids": [35]} for i in (1, 2)]

        def fetch(path, **kwargs):
            if path == "genre/movie/list":
                return {"genres": genres}
            if path == "discover/movie":
                return {"results": rows, "total_pages": 1}
            self.assertIn(path, ("movie/1", "movie/2"))
            row = rows[int(path[-1]) - 1]
            return {**row, "genres": genres[:1], "runtime": 90 if row["id"] == 1 else 105,
                    "keywords": {"keywords": [{"id": 8, "name": "Road Trip"}]},
                    "release_dates": {"results": [{"iso_3166_1": "FR", "release_dates": [
                        {"type": 3, "release_date": "1995-10-15"}]}]}}

        get.side_effect = fetch
        data = self.picks(region="FR", language="fr", max_minutes=90, era="1990s")
        get.assert_any_call("discover/movie", include_adult="false", include_video="false",
                            with_genres="35", with_original_language="fr", region="FR",
                            with_release_type="2|3|4|5|6", **{"with_runtime.lte": 90,
                            "release_date.gte": "1990-01-01", "release_date.lte": "1999-12-31"})
        self.assertEqual([row["title"] for row in data["results"]], ["Film 1"])
        self.assertIn("road trip", data["results"][0]["reason"])
