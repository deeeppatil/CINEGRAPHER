from rest_framework import serializers


class RatingInput(serializers.Serializer):
    score = serializers.IntegerField(min_value=1, max_value=10)


class ReviewInput(serializers.Serializer):
    text = serializers.CharField(max_length=5000)
    spoiler = serializers.BooleanField(default=False)


class OwnReview(ReviewInput):
    id = serializers.IntegerField()
    status = serializers.CharField()
    updated_at = serializers.DateTimeField()


class PublicReview(OwnReview):
    author = serializers.CharField(source="user.username")
    mine = serializers.BooleanField()
    like_count = serializers.IntegerField()
    liked = serializers.BooleanField()
    reported = serializers.BooleanField()


class ReportInput(serializers.Serializer):
    reason = serializers.CharField(max_length=1000)


class Summary(serializers.Serializer):
    average = serializers.FloatField(allow_null=True)
    count = serializers.IntegerField()
    watchlist = serializers.BooleanField()
    watched = serializers.BooleanField()
    rating = serializers.IntegerField(allow_null=True)
    review = OwnReview(allow_null=True)


class SavedMovie(serializers.Serializer):
    id = serializers.IntegerField()
    title = serializers.CharField()
    poster = serializers.CharField()


class ProfileEntry(serializers.Serializer):
    movie = SavedMovie()
    score = serializers.IntegerField(allow_null=True)
    review = OwnReview(allow_null=True)
    created_at = serializers.DateTimeField()
