from datetime import date
from io import StringIO

from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from .models import Credit, Genre, Movie, MovieRelease, Person


class CatalogueTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.movie = Movie.objects.create(provider="test", external_id="1", title="North", language="en")

    def test_release_dates_are_independent_by_country(self):
        for day, code in enumerate(["IN", "US"], start=1):
            self.movie.releases.create(country=code, release_date=date(2026, 1, day))
        self.assertEqual(self.movie.releases.get(country="US").release_date, date(2026, 1, 2))
        self.assertFalse(self.movie.releases.filter(country="FR").exists())
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.movie.releases.create(country="IN", release_date=date(2026, 1, 5))

    def test_invalid_country_is_rejected(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.movie.releases.create(country="ZZ", release_date=date(2026, 1, 1))

    def test_external_ids_are_unique_per_provider(self):
        Movie.objects.create(provider="other", external_id="1", title="South", language="hi")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Movie.objects.create(provider="test", external_id="1", title="South", language="hi")

    def test_zero_runtime_is_rejected_but_unknown_is_allowed(self):
        self.assertIsNone(self.movie.runtime_minutes)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Movie.objects.filter(pk=self.movie.pk).update(runtime_minutes=0)

    def test_person_can_act_and_direct_without_duplicate_credits(self):
        person = Person.objects.create(provider="test", external_id="2", name="Sam")
        for job in ["Actor", "Director"]:
            Credit.objects.create(movie=self.movie, person=person, job=job)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Credit.objects.create(movie=self.movie, person=person, job="Actor")

    def test_demo_seed_is_repeatable_and_isolated(self):
        for _ in range(2):
            call_command("seed_demo", stdout=StringIO())
        self.assertEqual(Movie.objects.filter(provider="demo").count(), 9)
        self.assertEqual(MovieRelease.objects.count(), 18)
        self.assertEqual(Credit.objects.count(), 36)
        self.assertEqual(Genre.objects.count(), 10)
        self.movie.refresh_from_db()
        self.assertEqual(self.movie.title, "North")
        movie = Movie.objects.get(provider="demo", external_id="signal")
        self.assertLess(movie.releases.get(country="US").release_date, timezone.localdate())
        self.assertGreater(movie.releases.get(country="IN").release_date, timezone.localdate())
