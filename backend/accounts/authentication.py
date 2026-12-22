from django.utils import timezone
from drf_spectacular.contrib.rest_framework_simplejwt import SimpleJWTScheme
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication

from .models import LoginSession


class SessionJWTAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        if not LoginSession.objects.filter(
            pk=validated_token.get("sid"), user=user, expires_at__gt=timezone.now()
        ).exists():
            raise AuthenticationFailed("Session expired. Please log in again.")
        return user


class SessionScheme(SimpleJWTScheme):
    target_class = SessionJWTAuthentication
