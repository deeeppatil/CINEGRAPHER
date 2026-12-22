from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models.functions import Lower
from django_countries import countries
from django_countries.fields import CountryField


class User(AbstractUser):
    email = models.EmailField(unique=True)
    region = CountryField()
    favourite_movies = models.ManyToManyField("movies.Movie", blank=True, related_name="+")
    favourite_genres = models.ManyToManyField("movies.Genre", blank=True, related_name="+")

    REQUIRED_FIELDS = ["email", "region"]

    class Meta(AbstractUser.Meta):
        constraints = [
            models.UniqueConstraint(Lower("email"), name="user_email_case_insensitive"),
            models.CheckConstraint(condition=models.Q(region__in=sorted(countries.countries)),
                                   name="user_region_code"),
        ]


class LoginSession(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    refresh_jti = models.CharField(max_length=32, unique=True)
    expires_at = models.DateTimeField(db_index=True)
