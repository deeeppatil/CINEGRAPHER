from django_countries import countries
from rest_framework import serializers


class RegionParams(serializers.Serializer):
    region = serializers.CharField(min_length=2, max_length=2, required=False)

    def validate_region(self, value):
        if value.upper() not in countries.countries:
            raise serializers.ValidationError("Unknown region.")
        return value.upper()


class PageParams(RegionParams):
    page = serializers.IntegerField(min_value=1, max_value=500, default=1)


class SearchParams(PageParams):
    listing = serializers.ChoiceField(
        choices=["discover", "trending", "released", "upcoming"], default="discover"
    )
    q = serializers.CharField(max_length=120, required=False)
    genre = serializers.CharField(max_length=80, required=False)
    actor = serializers.CharField(max_length=80, required=False)
    language = serializers.RegexField(r"^[a-z]{2}$", required=False)
    year = serializers.IntegerField(min_value=1870, max_value=2200, required=False)


class PeopleParams(serializers.Serializer):
    page = serializers.IntegerField(min_value=1, max_value=500, default=1)
    q = serializers.CharField(max_length=120)


class Option(serializers.Serializer):
    id = serializers.CharField()
    name = serializers.CharField()


class Actor(Option):
    character = serializers.CharField()
    photo = serializers.CharField()


class Card(serializers.Serializer):
    id = serializers.IntegerField()
    title = serializers.CharField()
    language = serializers.CharField()
    synopsis = serializers.CharField()
    runtime_minutes = serializers.IntegerField(allow_null=True)
    genres = serializers.ListField(child=serializers.CharField())
    poster = serializers.CharField()
    backdrop = serializers.CharField()
    release_date = serializers.DateField(allow_null=True)


class Detail(Card):
    directors = serializers.ListField(child=serializers.CharField())
    cast = Actor(many=True)
    trailer = serializers.CharField(allow_null=True)


class Results(serializers.Serializer):
    results = Card(many=True)
    page = serializers.IntegerField()
    has_next = serializers.BooleanField()


class PeopleResults(Results):
    results = Option(many=True)


class Regions(serializers.Serializer):
    demo = serializers.BooleanField()
    regions = Option(many=True)
