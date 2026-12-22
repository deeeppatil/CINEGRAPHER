from django.db.models import Avg, BooleanField, Case, Count, Exists, OuterRef, When
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework.exceptions import NotFound
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from movies.models import Movie
from movies.providers import get_provider
from . import serializers as s
from .models import Rating, Review, ReviewLike, ReviewReport, WatchedEntry, WatchlistEntry

LISTS = {"watched": WatchedEntry, "watchlist": WatchlistEntry}
COLLECTIONS = {**LISTS, "ratings": Rating, "reviews": Review}


def movie_for(movie_id):
    return get_object_or_404(Movie, pk=movie_id, provider=get_provider().name)


def visible_reviews():
    return Review.objects.filter(status=Review.Status.VISIBLE, movie__provider=get_provider().name)


def validated(schema, request):
    data = schema(data=request.data)
    data.is_valid(raise_exception=True)
    return data.validated_data


@method_decorator(never_cache, name="dispatch")
class CommunityView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(responses=s.Summary)
    def get(self, request, movie_id: int):
        movie = movie_for(movie_id)
        totals = movie.rating_set.aggregate(average=Avg("score"), count=Count("pk"))
        user = request.user
        own = {"rating": None, "review": None, "watchlist": False, "watched": False}
        if user.is_authenticated:
            own.update(
                rating=movie.rating_set.filter(user=user).values_list("score", flat=True).first(),
                review=movie.review_set.filter(user=user).first(),
                watchlist=movie.watchlistentry_set.filter(user=user).exists(),
                watched=movie.watchedentry_set.filter(user=user).exists(),
            )
        return Response(s.Summary({**totals, **own}).data)


@method_decorator(never_cache, name="dispatch")
class CollectionView(GenericAPIView):
    serializer_class = s.ProfileEntry

    @extend_schema(operation_id="profile_collection_list", responses=s.ProfileEntry(many=True))
    def get(self, request, collection: str):
        """Paginated watchlist, watched, ratings or reviews for the current user."""
        model = COLLECTIONS.get(collection)
        if not model:
            raise NotFound()
        provider = get_provider()
        entries = model.objects.filter(
            user=request.user, movie__provider=provider.name
        ).select_related("movie").order_by("-created_at", "-id")
        page = self.paginate_queryset(entries)
        films = provider.saved_movies([row.movie for row in page])
        items = [{
            "movie": films[row.movie_id], "score": getattr(row, "score", None),
            "review": row if model is Review else None, "created_at": row.created_at,
        } for row in page]
        return self.get_paginated_response(s.ProfileEntry(items, many=True).data)


class ListEntryView(APIView):
    def lookup(self, request, collection, movie_id):
        model = LISTS.get(collection)
        if not model:
            raise NotFound()
        return model.objects.filter(user=request.user, movie=movie_for(movie_id))

    @extend_schema(request=None, responses={204: None})
    def put(self, request, collection: str, movie_id: int):
        """Add a film to watchlist or watched. These lists are independent."""
        if collection not in LISTS:
            raise NotFound()
        LISTS[collection].objects.get_or_create(user=request.user, movie=movie_for(movie_id))
        return Response(status=204)

    @extend_schema(responses={204: None})
    def delete(self, request, collection: str, movie_id: int):
        self.lookup(request, collection, movie_id).delete()
        return Response(status=204)


@method_decorator(never_cache, name="dispatch")
class OwnActivityView(APIView):
    def get(self, request, movie_id: int):
        entry = get_object_or_404(self.model, user=request.user, movie=movie_for(movie_id))
        return Response(self.output(entry).data)

    def put(self, request, movie_id: int):
        fields = validated(self.input, request)
        obj, _ = self.model.objects.update_or_create(
            user=request.user, movie=movie_for(movie_id), defaults=fields,
        )
        return Response(self.output(obj).data)

    @extend_schema(responses={204: None})
    def delete(self, request, movie_id: int):
        self.model.objects.filter(user=request.user, movie=movie_for(movie_id)).delete()
        return Response(status=204)


@extend_schema_view(
    get=extend_schema(responses=s.RatingInput),
    put=extend_schema(request=s.RatingInput, responses=s.RatingInput),
)
class RatingView(OwnActivityView):
    model = Rating
    input = output = s.RatingInput


@extend_schema_view(
    get=extend_schema(responses=s.OwnReview),
    put=extend_schema(request=s.ReviewInput, responses=s.OwnReview),
)
class ReviewView(OwnActivityView):
    model = Review
    input = s.ReviewInput
    output = s.OwnReview


@method_decorator(never_cache, name="dispatch")
class ReviewsView(GenericAPIView):
    permission_classes = [AllowAny]
    serializer_class = s.PublicReview

    @extend_schema(operation_id="movie_reviews_list", responses=s.PublicReview(many=True))
    def get(self, request, movie_id: int):
        user_id = request.user.pk
        rows = visible_reviews().filter(movie=movie_for(movie_id)).select_related("user").annotate(
            mine=Case(When(user_id=user_id, then=True), default=False, output_field=BooleanField()),
            like_count=Count("reviewlike"),
            liked=Exists(ReviewLike.objects.filter(review_id=OuterRef("pk"), user_id=user_id)),
            reported=Exists(ReviewReport.objects.filter(review_id=OuterRef("pk"), user_id=user_id)),
        ).order_by("-created_at", "-id")
        return self.get_paginated_response(s.PublicReview(self.paginate_queryset(rows), many=True).data)


class LikeView(APIView):
    @extend_schema(request=None, responses={204: None})
    def put(self, request, review_id: int):
        review = get_object_or_404(visible_reviews(), pk=review_id)
        ReviewLike.objects.get_or_create(user=request.user, review=review)
        return Response(status=204)

    @extend_schema(responses={204: None})
    def delete(self, request, review_id: int):
        ReviewLike.objects.filter(user=request.user, review_id=review_id).delete()
        return Response(status=204)


class ReportView(APIView):
    @extend_schema(request=s.ReportInput, responses={204: None})
    def post(self, request, review_id: int):
        fields = validated(s.ReportInput, request)
        review = get_object_or_404(visible_reviews(), pk=review_id)
        ReviewReport.objects.get_or_create(user=request.user, review=review, defaults=fields)
        return Response(status=204)
