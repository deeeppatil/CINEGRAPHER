from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from community.serializers import SavedMovie
from movies.providers import get_provider
from movies.serializers import Option, PageParams
from .engine import ContentRecommender, WEIGHTS
from .moods import ERAS, PROFILES, mood_picks
from .services import favourites, recommend, save_favourites


class FavouritesInput(serializers.Serializer):
    movie_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), max_length=30)
    genre_ids = serializers.ListField(child=serializers.CharField(max_length=128), max_length=50)


class FavouritesResult(serializers.Serializer):
    movies = SavedMovie(many=True)
    genres = Option(many=True)


class NextParams(serializers.Serializer):
    movie_id = serializers.IntegerField(min_value=1, required=False)
    focus = serializers.ChoiceField(choices=list(WEIGHTS), default="balanced")
    page = serializers.IntegerField(min_value=1, max_value=500, default=1)


class Reference(serializers.Serializer):
    id = serializers.IntegerField()
    title = serializers.CharField()
    kind = serializers.ChoiceField(choices=["watched", "favourite", "rated", "voted"])


class SuggestionCard(SavedMovie):
    reason = serializers.CharField()
    genres = serializers.ListField(child=serializers.CharField())
    release_date = serializers.DateField(allow_null=True)
    runtime_minutes = serializers.IntegerField(allow_null=True)
    language = serializers.CharField()


class NextResult(serializers.Serializer):
    needs_setup = serializers.BooleanField()
    source = Reference(allow_null=True)
    sources = Reference(many=True)
    results = SuggestionCard(many=True)
    page = serializers.IntegerField()
    has_next = serializers.BooleanField()


@method_decorator(never_cache, name="dispatch")
class FavouritesView(APIView):
    @extend_schema(responses=FavouritesResult)
    def get(self, request):
        return Response(FavouritesResult(favourites(request.user, get_provider())).data)

    @extend_schema(request=FavouritesInput, responses=FavouritesResult)
    def put(self, request):
        """Replace your favourite films and genres for the active catalogue."""
        payload = FavouritesInput(data=request.data)
        payload.is_valid(raise_exception=True)
        provider = get_provider()
        save_favourites(request.user, provider, **payload.validated_data)
        return Response(FavouritesResult(favourites(request.user, provider)).data)


@method_decorator(never_cache, name="dispatch")
class NextView(APIView):
    engine = ContentRecommender()

    @extend_schema(parameters=[NextParams], responses=NextResult)
    def get(self, request):
        """Rank unseen films using a selected film or your recent positive viewing history."""
        params = NextParams(data=request.query_params)
        params.is_valid(raise_exception=True)
        values = params.validated_data
        result = recommend(request.user, get_provider(), self.engine, values.get("movie_id"),
                           values["focus"], values["page"])
        return Response(NextResult(result).data)


class MoodParams(PageParams):
    mood = serializers.ChoiceField(choices=list(PROFILES))
    mode = serializers.ChoiceField(choices=["match", "change"], default="match")
    language = serializers.RegexField(r"^[a-z]{2}$", required=False)
    max_minutes = serializers.IntegerField(min_value=1, max_value=1440, required=False)
    era = serializers.ChoiceField(choices=list(ERAS), required=False)


class MoodResult(serializers.Serializer):
    mood = serializers.CharField()
    mode = serializers.CharField()
    target = serializers.CharField()
    partial = serializers.BooleanField()
    results = SuggestionCard(many=True)
    page = serializers.IntegerField()
    has_next = serializers.BooleanField()


@method_decorator(never_cache, name="dispatch")
class MoodView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(parameters=[MoodParams], responses=MoodResult)
    def get(self, request):
        """Find films to match or change a mood. Signed-in viewers skip watched films."""
        params = MoodParams(data=request.query_params)
        params.is_valid(raise_exception=True)
        values = dict(params.validated_data)
        values.setdefault("region", str(getattr(request.user, "region", "IN")))
        result = mood_picks(request.user, get_provider(), **values)
        return Response(MoodResult(result).data)
