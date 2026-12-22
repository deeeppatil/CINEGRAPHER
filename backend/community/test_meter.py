from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from movies.models import Movie, MovieRelease
from movies.providers.base import ProviderUnavailable
from movies.providers.tmdb_client import Client

from .models import MeterVote, VoteChoice


@override_settings(MOVIE_PROVIDER="demo", METER_MIN_VOTES=5)
class MeterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.today = timezone.localdate()
        cls.film = Movie.objects.create(provider="demo", external_id="test", title="North", language="en")
        cls.film.releases.create(country="IN", release_date=cls.today)
        cls.film.releases.create(country="US", release_date=cls.today + timedelta(days=1))
        cls.base = f"/api/v1/movies/{cls.film.pk}/"
        cls.meter = cls.base + "meter/"
        cls.vote = cls.base + "vote/"
        cls.users = [
            User.objects.create_user(f"user{i}", f"viewer{i}@example.org", region="IN")
            for i in range(10)
        ]

    def setUp(self):
        self.client = APIClient()

    def populate(self, counts):
        choices = [choice for choice, count in zip(VoteChoice, counts) for _ in range(count)]
        MeterVote.objects.bulk_create([
            MeterVote(user=user, movie=self.film, choice=choice)
            for user, choice in zip(self.users, choices)
        ])

    def test_public_empty_and_requires_login_to_vote(self):
        response = self.client.get(self.meter)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        data = response.json()
        self.assertTrue(data["released"])
        self.assertFalse(data["can_vote"])
        self.assertIsNone(data["my_vote"])
        self.assertEqual(data["total_votes"], 0)
        self.assertEqual(data["verdict"], "Not enough votes yet")
        self.assertEqual([row["percentage"] for row in data["choices"]], [0, 0, 0])
        self.assertEqual(self.client.put(self.vote, {"choice": "skip"}).status_code, 401)
        self.assertEqual(self.client.delete(self.vote).status_code, 401)

    def test_threshold_precedes_tie_and_applies_at_exact_minimum(self):
        self.populate((2, 2, 0))
        self.assertEqual(self.client.get(self.meter).json()["verdict"], "Not enough votes yet")
        self.client.force_authenticate(self.users[4])
        result = self.client.put(self.vote, {"choice": "timepass"}).json()
        self.assertEqual(result["verdict"], "Timepass")
        self.assertEqual(result["total_votes"], 5)
        self.assertEqual(result["minimum_votes"], 5)
        self.assertEqual([r["percentage"] for r in result["choices"]], [40, 60, 0])
        self.assertEqual(self.client.delete(self.vote).status_code, 204)
        self.assertEqual(self.client.get(self.meter).json()["verdict"], "Not enough votes yet")

    def test_two_way_tie_and_global_count(self):
        self.populate((3, 3, 1))
        data = self.client.get(self.meter, {"region": "US"}).json()
        self.assertEqual(data["verdict"], "Mixed")
        self.assertFalse(data["released"])
        self.assertEqual(data["total_votes"], 7)
        self.assertEqual([r["count"] for r in data["choices"]], [3, 3, 1])

    def test_three_way_tie(self):
        self.populate((2, 2, 2))
        data = self.client.get(self.meter).json()
        self.assertEqual(data["verdict"], "Mixed")
        self.assertEqual([row["percentage"] for row in data["choices"]], [33.33] * 3)

    def test_plurality_and_lower_place_tie(self):
        self.populate((2, 2, 3))
        result = self.client.get(self.meter).json()
        self.assertEqual(result["verdict"], "Skip")
        self.assertEqual(result["choices"][2]["percentage"], 42.86)

    @override_settings(METER_MIN_VOTES=1)
    def test_release_today_and_idempotent_replacement(self):
        self.client.force_authenticate(self.users[0])
        for _ in range(2):
            data = self.client.put(self.vote, {"choice": "must_watch"}).json()
            self.assertEqual(data["verdict"], "Must Watch")
            self.assertTrue(data["can_vote"])
        data = self.client.put(self.vote, {"choice": "skip"}).json()
        self.assertEqual(data["total_votes"], 1)
        self.assertEqual(data["my_vote"], "skip")
        self.assertEqual(data["choices"][2]["percentage"], 100)
        self.assertEqual(MeterVote.objects.count(), 1)

    def test_user_boundaries_and_movie_isolation(self):
        self.populate((1, 0, 0))
        other = Movie.objects.create(provider="demo", external_id="other", title="East", language="en")
        MeterVote.objects.create(movie=other, user=self.users[0], choice="skip")
        self.client.force_authenticate(self.users[1])
        self.assertIsNone(self.client.get(self.meter).json()["my_vote"])
        result = self.client.put(self.vote, {"choice": "timepass", "user": self.users[0].pk}).json()
        self.assertEqual(result["total_votes"], 2)
        for _ in range(2):
            self.assertEqual(self.client.delete(self.vote).status_code, 204)
        self.assertEqual(MeterVote.objects.filter(user=self.users[0]).count(), 2)
        self.assertEqual(self.client.get(self.meter).json()["total_votes"], 1)

    def test_unreleased_and_unknown_cannot_be_overridden(self):
        user = self.users[0]
        for region in ("US", "DE"):
            user.region = region
            user.save()
            self.client.force_authenticate(user)
            data = self.client.get(self.meter, {"region": "IN"}).json()
            self.assertEqual(data["region"], region)
            self.assertFalse(data["released"])
            self.assertFalse(data["can_vote"])
            result = self.client.put(self.vote + "?region=IN", {"choice": "skip", "region": "IN"})
            self.assertEqual(result.status_code, 403)
        self.assertFalse(MeterVote.objects.exists())

    def test_change_of_region_allows_withdrawal_only(self):
        self.populate((1, 0, 0))
        user = self.users[0]
        user.region = "US"
        user.save()
        self.client.force_authenticate(user)
        self.assertEqual(self.client.put(self.vote, {"choice": "skip"}).status_code, 403)
        self.assertEqual(MeterVote.objects.get().choice, "must_watch")
        self.assertEqual(self.client.delete(self.vote).status_code, 204)
        self.assertFalse(MeterVote.objects.exists())

    def test_invalid_options_and_movies(self):
        self.client.force_authenticate(self.users[0])
        for payload in ({}, {"choice": "mixed"}, {"choice": "watch"}, {"choice": None}):
            self.assertEqual(self.client.put(self.vote, payload, format="json").status_code, 400)
        self.assertEqual(self.client.get(self.meter + "?region=ZZ").status_code, 400)
        self.assertEqual(self.client.get("/api/v1/movies/9999999/meter/").status_code, 404)
        self.assertFalse(MeterVote.objects.exists())

    @override_settings(MOVIE_PROVIDER="tmdb", TMDB_READ_ACCESS_TOKEN="test")
    @patch.object(Client, "get")
    def test_postponed_release_and_provider_failure_do_not_accept_votes(self, get):
        self.film.provider = "tmdb"
        self.film.external_id = "42"
        self.film.save()
        self.client.force_authenticate(self.users[0])
        get.return_value = {"id": 42, "release_dates": {"results": [
            {"iso_3166_1": "IN", "release_dates": [
                {"type": 1, "release_date": self.today.isoformat()},
                {"type": 3, "release_date": (self.today + timedelta(days=7)).isoformat()},
            ]},
        ]}}
        self.assertEqual(self.client.put(self.vote, {"choice": "skip"}).status_code, 403)
        get.side_effect = ProviderUnavailable()
        self.assertEqual(self.client.put(self.vote, {"choice": "skip"}).status_code, 503)
        self.assertFalse(MeterVote.objects.exists())

    def test_demo_examples_are_repeatable_and_released(self):
        call_command("seed_demo", stdout=StringIO())
        for _ in range(2):
            call_command("seed_meter", stdout=StringIO())
        self.assertEqual(MeterVote.objects.count(), 42)
        for vote in MeterVote.objects.select_related("user"):
            self.assertFalse(vote.user.is_active)
            self.assertFalse(vote.user.has_usable_password())
            self.assertTrue(MovieRelease.objects.filter(
                movie_id=vote.movie_id, country=vote.user.region, release_date__lte=self.today,
            ).exists())
