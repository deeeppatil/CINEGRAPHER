from django.db import IntegrityError, transaction
from django.test import TestCase

from movies.models import Genre, Movie

from .models import User


class UserTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("viewer", "viewer@example.com", region="IN")

    def test_email_unique_regardless_of_case(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user("second", "VIEWER@example.com", region="US")

    def test_region_required(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user("second", "second@example.com")

    def test_favourites_cannot_duplicate(self):
        film = Movie.objects.create(provider="test", external_id="1", title="One", language="en")
        genre = Genre.objects.create(provider="test", external_id="1", name="Drama")
        for relation, record in [(self.user.favourite_movies, film), (self.user.favourite_genres, genre)]:
            relation.add(record)
            relation.add(record)
            self.assertEqual(relation.count(), 1)
