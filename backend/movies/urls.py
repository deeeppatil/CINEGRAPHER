from django.urls import path

from . import views

urlpatterns = [
    path("movies/", views.movies, name="movies"),
    path("movies/<int:movie_id>/", views.detail, name="movie-detail"),
    path("movies/<int:movie_id>/similar/", views.similar, name="movie-similar"),
    path("genres/", views.genres, name="genres"),
    path("languages/", views.languages, name="languages"),
    path("regions/", views.regions, name="regions"),
    path("people/", views.people, name="people"),
]
