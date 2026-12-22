from django.urls import path

from .views import FavouritesView, MoodView, NextView

urlpatterns = [
    path("me/favourites/", FavouritesView.as_view(), name="favourites"),
    path("recommendations/next/", NextView.as_view(), name="next-watch"),
    path("recommendations/mood/", MoodView.as_view(), name="mood-picks"),
]
