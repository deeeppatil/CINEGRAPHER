from django.core.validators import MinValueValidator
from django.db import models
from django_countries import countries
from django_countries.fields import CountryField


class ProviderRecord(models.Model):
    provider = models.CharField(max_length=32)
    external_id = models.CharField(max_length=128)
    refreshed_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True
        constraints = [
            models.UniqueConstraint(fields=["provider", "external_id"],
                                    name="%(class)s_provider_identity"),
        ]


class NamedRecord(ProviderRecord):
    name = models.CharField(max_length=255, db_index=True)

    class Meta(ProviderRecord.Meta):
        abstract = True

    def __str__(self):
        return self.name


class Genre(NamedRecord):
    pass


class Keyword(NamedRecord):
    pass


class Person(NamedRecord):
    profile_path = models.CharField(max_length=500, blank=True)


class Movie(ProviderRecord):
    title = models.CharField(max_length=500, db_index=True)
    synopsis = models.TextField(blank=True)
    language = models.CharField(max_length=12, db_index=True)
    runtime_minutes = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1)]
    )
    poster_path = models.CharField(max_length=500, blank=True)
    backdrop_path = models.CharField(max_length=500, blank=True)
    genres = models.ManyToManyField(Genre, related_name="movies", blank=True)
    keywords = models.ManyToManyField(Keyword, related_name="movies", blank=True)

    class Meta(ProviderRecord.Meta):
        constraints = [
            *ProviderRecord.Meta.constraints,
            models.CheckConstraint(condition=models.Q(runtime_minutes__gt=0),
                                   name="positive_movie_runtime"),
        ]

    def __str__(self):
        return self.title


class MovieRelease(models.Model):
    """The first public release in a country. No row means unknown."""
    movie = models.ForeignKey(Movie, related_name="releases", on_delete=models.CASCADE)
    country = CountryField()
    release_date = models.DateField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["movie", "country"], name="unique_country_release"),
            models.CheckConstraint(condition=models.Q(country__in=sorted(countries.countries)),
                                   name="release_country_code"),
        ]
        indexes = [models.Index(fields=["country", "release_date"])]


class Credit(models.Model):
    movie = models.ForeignKey(Movie, related_name="credits", on_delete=models.CASCADE)
    person = models.ForeignKey(Person, related_name="credits", on_delete=models.CASCADE)
    job = models.CharField(max_length=128, db_index=True)
    character = models.CharField(max_length=500, blank=True)
    billing_order = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["movie", "person", "job", "character"],
                                    name="unique_movie_credit")
        ]


class Trailer(models.Model):
    movie = models.ForeignKey(Movie, related_name="trailers", on_delete=models.CASCADE)
    site = models.CharField(max_length=32)
    video_key = models.CharField(max_length=128)
    title = models.CharField(max_length=500, blank=True)
    official = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["movie", "site", "video_key"],
                                    name="unique_movie_trailer")
        ]
