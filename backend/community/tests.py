from django.db import IntegrityError, transaction
from django.test import TestCase

from accounts.models import User
from movies.models import Movie

from .models import (
    MeterVote, Rating, Review, ReviewLike, ReviewReport, VoteChoice,
    WatchedEntry, WatchlistEntry,
)


class ActivityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("viewer", "viewer@example.com", region="US")
        cls.other = User.objects.create_user("friend", "friend@example.com", region="IN")
        cls.movie = Movie.objects.create(provider="test", external_id="1", title="North", language="en")

    def test_user_movie_pairs_are_unique_per_activity(self):
        for model, fields in [
            (Rating, {"score": 10}), (Review, {"text": "Lovely"}),
            (MeterVote, {"choice": VoteChoice.TIMEPASS}),
            (WatchedEntry, {}), (WatchlistEntry, {}),
        ]:
            with self.subTest(model=model):
                model.objects.create(user=self.user, movie=self.movie, **fields)
                model.objects.create(user=self.other, movie=self.movie, **fields)
                with self.assertRaises(IntegrityError), transaction.atomic():
                    model.objects.create(user=self.user, movie=self.movie, **fields)

    def test_rating_limits_and_updates(self):
        rating = Rating.objects.create(user=self.user, movie=self.movie, score=1)
        rating.score = 10
        rating.save()
        for invalid in [0, 11]:
            with self.assertRaises(IntegrityError), transaction.atomic():
                Rating.objects.filter(pk=rating.pk).update(score=invalid)
        rating.refresh_from_db()
        self.assertEqual(rating.score, 10)

    def test_meter_choices(self):
        for choice in VoteChoice.values:
            MeterVote.objects.update_or_create(
                user=self.user, movie=self.movie, defaults={"choice": choice}
            )
        self.assertEqual(MeterVote.objects.count(), 1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            MeterVote.objects.update(choice="maybe")

    def test_likes_and_reports_are_unique_and_follow_review_deletion(self):
        review = Review.objects.create(user=self.user, movie=self.movie, text="Ending", spoiler=True)
        for model, attrs in [(ReviewLike, {}), (ReviewReport, {"reason": "Spam"})]:
            model.objects.create(user=self.other, review=review, **attrs)
            with self.assertRaises(IntegrityError), transaction.atomic():
                model.objects.create(user=self.other, review=review, **attrs)
        review.delete()
        self.assertFalse(ReviewLike.objects.exists())
        self.assertFalse(ReviewReport.objects.exists())
