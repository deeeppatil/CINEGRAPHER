from io import StringIO
from unittest.mock import patch

from django.core.cache import cache
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from accounts.models import User
from community.models import MeterVote, Rating, WatchedEntry, WatchlistEntry
from movies.models import Movie
from .engine import ContentRecommender, Film, Preferences


class RankingTests(SimpleTestCase):
    def rank(self, films, focus="balanced", **preferences):
        return ContentRecommender().rank(films, Preferences(1, **preferences), 1, focus)

    def test_focus_requires_shared_ids_and_explains_match(self):
        films = [
            Film(1, "First", actors={"7": "Asha"}, directors={"8": "Lee"}, genres={"9": "Drama"}),
            Film(2, "Cast", actors={"7": "Asha"}),
            Film(3, "Crew", directors={"8": "Lee"}),
            Film(4, "Genre", genres={"9": "Drama"}, actors={"10": "Asha"}),
        ]
        for focus, expected, name in [("actors", 2, "Asha"), ("director", 3, "Lee"),
                                      ("genre", 4, "drama")]:
            with self.subTest(focus=focus):
                result = self.rank(films, focus)
                self.assertEqual([r.movie_id for r in result], [expected])
                self.assertIn(name, result[0].reason)

    def test_style_prefers_shared_themes_and_synopsis_over_cast(self):
        films = [
            Film(1, "Source", keywords={"1": "voyage"}, actors={"7": "Asha"},
                 synopsis="A ship crosses the frozen sea"),
            Film(2, "Cast", actors={"7": "Asha"}),
            Film(3, "Setting", synopsis="Sailors brave a frozen sea"),
            Film(4, "Themes", keywords={"1": "voyage"}, synopsis="A ship crosses the frozen sea"),
        ]
        result = self.rank(films, "style")
        self.assertEqual([r.movie_id for r in result], [4, 3])
        self.assertIn("voyage", result[0].reason)
        self.assertIn("frozen sea", result[1].reason)

    def test_missing_source_empty_metadata_and_stop_words(self):
        self.assertEqual(self.rank([Film(2, "Other")]), [])
        self.assertEqual(self.rank([Film(1, "Empty"), Film(2, "Other")]), [])
        self.assertEqual(self.rank([Film(1, "First", synopsis="and the"),
                                    Film(2, "Second", synopsis="and")]), [])

    def test_feedback_changes_order_and_excludes_known_movies(self):
        drama = {"1": "Drama"}
        films = [
            Film(1, "Source", genres=drama),
            Film(2, "History", actors={"7": "Asha"}),
            Film(3, "Related", genres=drama, actors={"7": "Asha"}),
            Film(4, "Alternative", genres=drama, actors={"8": "Bob"}),
            Film(5, "Known", genres=drama),
        ]
        for feedback, first in [
            ({"ratings": {2: 10}}, 3), ({"ratings": {2: 1}}, 4),
            ({"votes": {2: "must_watch"}}, 3), ({"votes": {2: "skip"}}, 4),
            ({"votes": {2: "timepass"}}, 3), ({"watched": {1, 2}}, 3),
        ]:
            with self.subTest(feedback=feedback):
                results = self.rank(films, favourites={5}, **feedback)
                self.assertEqual({r.movie_id for r in results}, {3, 4})
                self.assertEqual(results[0].movie_id, first)
                self.assertGreater(results[0].score, results[1].score)

    def test_stable_ties_and_genre_preference(self):
        cast = {"1": "Kim"}
        films = [Film(1, "Source", actors=cast), Film(3, "Third", actors=cast, genres={"2": "Drama"}),
                 Film(2, "Second", actors=cast)]
        self.assertEqual([i.movie_id for i in self.rank(films)], [2, 3])
        best = self.rank(films, genres={"2"})[0]
        self.assertEqual(best.movie_id, 3)
        self.assertIn("Drama", best.reason)


@override_settings(MOVIE_PROVIDER="demo")
class RecommendationApiTests(TestCase):
    favourites = "/api/v1/me/favourites/"
    next_watch = "/api/v1/recommendations/next/"

    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=StringIO())
        cls.films = {m.external_id: m for m in Movie.objects.filter(provider="demo")}
        cls.orbit = cls.films["orbit"]
        cls.user = User.objects.create_user("viewer", "viewer@example.org", region="IN")

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def save(self, movies, genres):
        return self.client.put(self.favourites, {"movie_ids": movies, "genre_ids": genres}, format="json")

    def test_auth_and_cold_start(self):
        response = self.client.get(self.next_watch)
        self.assertTrue(response.json()["needs_setup"])
        self.assertIn("no-store", response["Cache-Control"])
        for path in (self.next_watch, self.favourites):
            self.assertEqual(APIClient().get(path).status_code, 401)

    def test_replacing_favourites_is_provider_scoped_and_validated(self):
        other = Movie.objects.create(provider="tmdb", external_id="132", title="Other")
        self.user.favourite_movies.add(other)
        for _ in range(2):
            result = self.save([self.orbit.pk] * 2, ["adventure"] * 2).json()
            self.assertEqual([m["id"] for m in result["movies"]], [self.orbit.pk])
            self.assertEqual(result["genres"], [{"id": "adventure", "name": "Adventure"}])
        for ids, genres in [([other.pk], []), ([], ["nonexistent"]), ([1] * 31, [])]:
            self.assertEqual(self.save(ids, genres).status_code, 400)
        self.assertEqual(self.client.get(self.favourites).json(), result)
        self.assertEqual(self.client.get(self.next_watch).json()["source"]["kind"], "favourite")
        self.assertEqual(self.save([], []).json(), {"movies": [], "genres": []})
        self.assertEqual(list(self.user.favourite_movies.all()), [other])

    def test_history_is_private_and_request_is_validated(self):
        other = User.objects.create_user("other", "other@example.org", region="US")
        WatchedEntry.objects.create(user=other, movie=self.orbit)
        self.assertTrue(self.client.get(self.next_watch).json()["needs_setup"])
        for params in [{"movie_id": self.orbit.pk}, {"focus": "unknown"}, {"page": 0}]:
            self.assertEqual(self.client.get(self.next_watch, params).status_code, 400)

    def test_recent_watch_director_matches_and_country_dates(self):
        WatchedEntry.objects.create(user=self.user, movie=self.films["tide"])
        WatchedEntry.objects.create(user=self.user, movie=self.orbit)
        WatchlistEntry.objects.create(user=self.user, movie=self.films["signal"])
        data = self.client.get(self.next_watch, {"focus": "director"}).json()
        self.assertEqual(data["source"], {"id": self.orbit.pk, "title": "Orbit Zero", "kind": "watched"})
        self.assertCountEqual([m["id"] for m in data["results"]],
                              [self.films[name].pk for name in ("signal", "hollow")])
        for item in data["results"]:
            self.assertIn("Riya Vale", item["reason"])
            release = Movie.objects.get(pk=item["id"]).releases.get(country="IN")
            self.assertEqual(item["release_date"], release.release_date.isoformat())
        data = self.client.get(self.next_watch, {"movie_id": self.films["tide"].pk}).json()
        self.assertEqual(data["source"]["id"], self.films["tide"].pk)
        self.assertNotIn(self.orbit.pk, [m["id"] for m in data["results"]])

    def test_positive_feedback_seeds_and_negative_feedback_excludes(self):
        MeterVote.objects.create(user=self.user, movie=self.films["hollow"], choice="skip")
        self.assertTrue(self.client.get(self.next_watch).json()["needs_setup"])
        Rating.objects.create(user=self.user, movie=self.orbit, score=9)
        data = self.client.get(self.next_watch, {"focus": "director"}).json()
        self.assertEqual(data["source"]["kind"], "rated")
        self.assertEqual([m["id"] for m in data["results"]], [self.films["signal"].pk])
        MeterVote.objects.create(user=self.user, movie=self.films["signal"], choice="must_watch")
        self.assertEqual(self.client.get(self.next_watch).json()["source"]["kind"], "voted")
        data = self.client.get(self.next_watch, {"movie_id": self.orbit.pk, "focus": "director"}).json()
        self.assertEqual(data["results"], [])

    def test_pagination_and_long_history(self):
        self.user.favourite_movies.add(self.orbit)
        genre = self.orbit.genres.get(external_id="adventure")
        for i in range(56):
            film = Movie.objects.create(provider="demo", external_id=f"extra{i}", title=f"Extra {i}")
            film.genres.add(genre)
            if i < 41:
                WatchedEntry.objects.create(user=self.user, movie=film)
        pages = [self.client.get(self.next_watch, {"focus": "genre", "page": page}).json()
                 for page in (1, 2)]
        self.assertEqual(len(pages[0]["sources"]), 40)
        self.assertIn(self.orbit.pk, [s["id"] for s in pages[0]["sources"]])
        self.assertEqual(len(pages[0]["results"]), 12)
        self.assertTrue(pages[0]["has_next"])
        self.assertFalse(pages[1]["has_next"])
        ids = [m["id"] for page in pages for m in page["results"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ids), 17)
        self.assertFalse(WatchedEntry.objects.filter(movie_id__in=ids).exists())

    @override_settings(MOVIE_PROVIDER="tmdb", TMDB_READ_ACCESS_TOKEN="test-token")
    @patch("movies.providers.tmdb_client.Client.get")
    def test_provider_fetches_missing_metadata_and_matches_by_cast(self, get):
        seed = Movie.objects.create(provider="tmdb", external_id="1", title="First")
        WatchedEntry.objects.create(user=self.user, movie=seed)
        genre = {"id": 9, "name": "Drama"}
        cast = [{"id": 25, "name": "Mira", "order": 0}]
        detail = {"original_language": "en", "genres": [genre], "credits": {"cast": cast},
                  "keywords": {"keywords": [{"id": 5, "name": "voyage"}]}}

        def fetch(path, **kwargs):
            return {
                "movie/1": dict(detail, id=1, title="First"),
                "movie/2": dict(detail, id=2, title="Second"),
                "genre/movie/list": {"genres": [genre]},
                "discover/movie": {"results": [{"id": 2, "title": "Second", "genre_ids": [9],
                                                "original_language": "en"}], "total_pages": 1},
            }[path]

        get.side_effect = fetch
        data = self.client.get(self.next_watch, {"focus": "actors"}).json()
        get.assert_any_call("discover/movie", include_adult="false", include_video="false", with_cast="25")
        self.assertEqual([m["title"] for m in data["results"]], ["Second"])
        self.assertIn("Mira", data["results"][0]["reason"])
        self.assertTrue(seed.keywords.filter(name="voyage").exists())
