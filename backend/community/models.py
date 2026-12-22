from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class MovieActivity(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    movie = models.ForeignKey("movies.Movie", on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True
        constraints = [
            models.UniqueConstraint(fields=["user", "movie"], name="unique_user_%(class)s")
        ]


class WatchlistEntry(MovieActivity):
    pass


class WatchedEntry(MovieActivity):
    pass


class Rating(MovieActivity):
    score = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(10)])
    updated_at = models.DateTimeField(auto_now=True)

    class Meta(MovieActivity.Meta):
        constraints = [
            *MovieActivity.Meta.constraints,
            models.CheckConstraint(condition=models.Q(score__range=(1, 10)), name="rating_1_to_10"),
        ]


class Review(MovieActivity):
    class Status(models.TextChoices):
        VISIBLE = "visible"
        HIDDEN = "hidden"

    text = models.TextField()
    spoiler = models.BooleanField(default=False)
    status = models.CharField(max_length=10, choices=Status, default=Status.VISIBLE)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta(MovieActivity.Meta):
        constraints = [
            *MovieActivity.Meta.constraints,
            models.CheckConstraint(condition=~models.Q(text=""), name="nonempty_review"),
            models.CheckConstraint(condition=models.Q(status__in=["visible", "hidden"]),
                                   name="valid_review_status"),
        ]


class VoteChoice(models.TextChoices):
    MUST_WATCH = "must_watch", "Must Watch"
    TIMEPASS = "timepass", "Timepass"
    SKIP = "skip", "Skip"


class MeterVote(MovieActivity):
    choice = models.CharField(max_length=10, choices=VoteChoice)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta(MovieActivity.Meta):
        constraints = [
            *MovieActivity.Meta.constraints,
            models.CheckConstraint(condition=models.Q(choice__in=VoteChoice.values),
                                   name="valid_meter_choice"),
        ]


class ReviewActivity(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    review = models.ForeignKey(Review, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True
        constraints = [
            models.UniqueConstraint(fields=["user", "review"], name="unique_user_%(class)s")
        ]


class ReviewLike(ReviewActivity):
    pass


class ReviewReport(ReviewActivity):
    class Status(models.TextChoices):
        OPEN = "open"
        RESOLVED = "resolved"
        DISMISSED = "dismissed"

    reason = models.TextField()
    status = models.CharField(max_length=10, choices=Status, default=Status.OPEN, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta(ReviewActivity.Meta):
        constraints = [
            *ReviewActivity.Meta.constraints,
            models.CheckConstraint(condition=~models.Q(reason=""), name="nonempty_report_reason"),
            models.CheckConstraint(condition=models.Q(status__in=["open", "resolved", "dismissed"]),
                                   name="valid_report_status"),
        ]
