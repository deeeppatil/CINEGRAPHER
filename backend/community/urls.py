from django.urls import path

from . import meter_views, views

urlpatterns = [
    path("movies/<int:movie_id>/meter/", meter_views.MeterView.as_view(), name="meter"),
    path("movies/<int:movie_id>/vote/", meter_views.VoteView.as_view(), name="vote"),
    path("me/<str:collection>/", views.CollectionView.as_view()),
    path("me/<str:collection>/<int:movie_id>/", views.ListEntryView.as_view()),
    path("movies/<int:movie_id>/community/", views.CommunityView.as_view()),
    path("movies/<int:movie_id>/rating/", views.RatingView.as_view()),
    path("movies/<int:movie_id>/review/", views.ReviewView.as_view()),
    path("movies/<int:movie_id>/reviews/", views.ReviewsView.as_view()),
    path("reviews/<int:review_id>/like/", views.LikeView.as_view()),
    path("reviews/<int:review_id>/report/", views.ReportView.as_view()),
]
