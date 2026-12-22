from datetime import datetime, timezone as tz

from django.conf import settings
from django.contrib.auth import authenticate
from django.db import IntegrityError, transaction
from django.middleware.csrf import get_token
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from drf_spectacular.utils import extend_schema
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import AuthenticationFailed, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from . import serializers as s
from .models import LoginSession

COOKIE = "cine_refresh"
PATH = "/api/v1/auth/"


def current_refresh(request):
    raw = request.COOKIES.get(COOKIE)
    if raw:
        try:
            return RefreshToken(raw)
        except TokenError:
            pass
    return None


def revoke(request):
    token = current_refresh(request)
    if token:
        LoginSession.objects.filter(pk=token.get("sid"), user_id=token["user_id"]).delete()


def start_session(user, session=None):
    refresh = RefreshToken.for_user(user)
    if session is None:
        session = LoginSession(user=user)
    session.refresh_jti = refresh["jti"]
    session.expires_at = datetime.fromtimestamp(refresh["exp"], tz.utc)
    session.save()
    refresh["sid"] = session.pk
    return refresh


def set_refresh_cookie(response, refresh):
    response.set_cookie(
        COOKIE, str(refresh), path=PATH, httponly=True, secure=not settings.DEBUG,
        samesite="Strict", max_age=int(refresh.lifetime.total_seconds()),
    )
    return response


def issue(user, session=None, status=200):
    refresh = start_session(user, session)
    response = Response({"access": str(refresh.access_token), "user": s.Profile(user).data}, status=status)
    return set_refresh_cookie(response, refresh)


@method_decorator(never_cache, name="dispatch")
class SessionView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "session"

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        # DRF views bypass Django's global CSRF middleware. Protect even anonymous logins.
        SessionAuthentication().enforce_csrf(request)


class CsrfView(SessionView):
    @extend_schema(responses=s.CsrfInfo)
    def get(self, request):
        """Send the csrf field as X-CSRFToken on all authentication POST requests."""
        return Response({"csrf": get_token(request._request), "has_session": COOKIE in request.COOKIES})


class SignupView(SessionView):
    throttle_scope = "credentials"

    @extend_schema(request=s.Signup, responses={201: s.Credentials})
    @transaction.atomic
    def post(self, request):
        serializer = s.Signup(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            user = serializer.save()
        except IntegrityError as exc:
            raise ValidationError("That username or email is already registered.") from exc
        revoke(request)
        return issue(user, status=201)


class LoginView(SessionView):
    throttle_scope = "credentials"

    @extend_schema(request=s.Login, responses=s.Credentials)
    def post(self, request):
        serializer = s.Login(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = authenticate(request=request._request, **serializer.validated_data)
        if user is None:
            return Response({"detail": "Incorrect username or password."}, status=401)
        with transaction.atomic():
            revoke(request)
            return issue(user)


class RefreshView(SessionView):
    @extend_schema(request=None, responses=s.Credentials)
    @transaction.atomic
    def post(self, request):
        """Rotate the HttpOnly refresh cookie. Only the current token can be used."""
        token = current_refresh(request)
        if token:
            session = LoginSession.objects.select_for_update().filter(
                pk=token.get("sid"), user_id=token["user_id"],
                refresh_jti=token["jti"], expires_at__gt=timezone.now(),
            ).first()
            if session:
                try:
                    user = JWTAuthentication().get_user(token)
                except AuthenticationFailed:
                    session.delete()
                else:
                    return issue(user, session)
        return Response({"detail": "Please log in again."}, status=401)


class LogoutView(SessionView):
    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        revoke(request)
        response = Response(status=204)
        response.delete_cookie(COOKIE, path=PATH, samesite="Strict")
        return response


@method_decorator(never_cache, name="dispatch")
class MeView(APIView):
    @extend_schema(responses=s.Profile)
    def get(self, request):
        return Response(s.Profile(request.user).data)

    @extend_schema(request=s.Profile, responses=s.Profile)
    def patch(self, request):
        profile = s.Profile(request.user, data=request.data, partial=True)
        profile.is_valid(raise_exception=True)
        try:
            profile.save()
        except IntegrityError as exc:
            raise ValidationError("That username is taken.") from exc
        return Response(profile.data)
