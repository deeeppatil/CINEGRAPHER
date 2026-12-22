from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from movies.models import Movie
from movies.providers import get_provider
from movies.serializers import RegionParams
from .meter import is_released, snapshot
from .models import MeterVote, VoteChoice


class VoteInput(serializers.Serializer):
    choice = serializers.ChoiceField(choices=VoteChoice.choices)


class VoteShare(VoteInput):
    label = serializers.CharField()
    count = serializers.IntegerField()
    percentage = serializers.FloatField()


class MeterResult(serializers.Serializer):
    total_votes = serializers.IntegerField()
    minimum_votes = serializers.IntegerField()
    verdict = serializers.CharField()
    choices = VoteShare(many=True)
    my_vote = serializers.ChoiceField(choices=VoteChoice.choices, allow_null=True)
    region = serializers.CharField()
    release_date = serializers.DateField(allow_null=True)
    released = serializers.BooleanField()
    can_vote = serializers.BooleanField()


def local_release(movie_id, region):
    provider = get_provider()
    movie = get_object_or_404(Movie, pk=movie_id, provider=provider.name)
    return movie, provider.release_date(movie, region)


def meter_response(movie, user, region, day):
    return Response(MeterResult(snapshot(movie, user, region, day)).data)


@method_decorator(never_cache, name="dispatch")
class MeterView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(parameters=[RegionParams], responses=MeterResult)
    def get(self, request, movie_id: int):
        """Global vote shares and verdict. Only guests use the region query parameter."""
        params = RegionParams(data=request.query_params)
        params.is_valid(raise_exception=True)
        region = (request.user.region.code if request.user.is_authenticated
                  else params.validated_data.get("region", "IN"))
        movie, day = local_release(movie_id, region)
        return meter_response(movie, request.user, region, day)


@method_decorator(never_cache, name="dispatch")
class VoteView(APIView):
    @extend_schema(request=VoteInput, responses={200: MeterResult, 403: None})
    def put(self, request, movie_id: int):
        """Cast or replace your vote after release in your account's country."""
        data = VoteInput(data=request.data)
        data.is_valid(raise_exception=True)
        region = request.user.region.code
        movie, day = local_release(movie_id, region)
        if not is_released(day):
            raise PermissionDenied("Voting requires a confirmed release in your country.")
        MeterVote.objects.update_or_create(
            movie=movie, user=request.user, defaults=data.validated_data,
        )
        return meter_response(movie, request.user, region, day)

    @extend_schema(responses={204: None})
    def delete(self, request, movie_id: int):
        """Withdraw your own vote, even if your release region has changed."""
        movie = get_object_or_404(Movie, pk=movie_id, provider=get_provider().name)
        MeterVote.objects.filter(movie=movie, user=request.user).delete()
        return Response(status=204)
