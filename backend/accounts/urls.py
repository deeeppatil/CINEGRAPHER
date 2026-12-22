from django.urls import path

from . import google, views

urlpatterns = [
    path("auth/google/", google.GoogleStart.as_view(), name="google-start"),
    path("auth/google/callback/", google.GoogleCallback.as_view(), name="google-callback"),
    path("auth/csrf/", views.CsrfView.as_view(), name="csrf"),
    path("auth/signup/", views.SignupView.as_view(), name="signup"),
    path("auth/login/", views.LoginView.as_view(), name="login"),
    path("auth/refresh/", views.RefreshView.as_view(), name="refresh"),
    path("auth/logout/", views.LogoutView.as_view(), name="logout"),
    path("me/", views.MeView.as_view(), name="me"),
]
