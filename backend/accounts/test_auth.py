from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .models import LoginSession, User
from .views import COOKIE


class AuthTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.client = APIClient(enforce_csrf_checks=True)
        self.fields = {"username": "viewer", "email": "Viewer@example.org",
                       "password": "Cliff.Light-8731!!", "region": "IN"}
        self.csrf = self.client.get("/api/v1/auth/csrf/").json()["csrf"]

    def post(self, action, data=None):
        return self.client.post(f"/api/v1/auth/{action}/", data or {}, format="json",
                                HTTP_X_CSRFTOKEN=self.csrf)

    def signup(self):
        response = self.post("signup", self.fields)
        self.assertEqual(response.status_code, 201, response.content)
        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + response.json()["access"])
        return response

    def test_signup_cookie_password_and_profile(self):
        response = self.signup()
        self.assertEqual(set(response.json()), {"access", "user"})
        self.assertNotIn("password", response.json()["user"])
        self.assertTrue(User.objects.get().check_password(self.fields["password"]))
        cookie = response.cookies[COOKIE]
        self.assertTrue(cookie["httponly"])
        self.assertTrue(cookie["secure"])
        self.assertEqual(cookie["samesite"], "Strict")
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(cookie["path"], "/api/v1/auth/")
        result = self.client.patch("/api/v1/me/", {"region": "US", "is_staff": True}, format="json")
        self.assertEqual(result.json()["region"], "US")
        self.assertFalse(User.objects.get().is_staff)
        self.assertEqual(self.client.get("/api/v1/me/").json()["email"], "viewer@example.org")

    def test_bad_login_and_registration(self):
        for invalid in [{"password": "1234"}, {"email": "bad"}, {"region": "ZZ"}]:
            self.assertEqual(self.post("signup", {**self.fields, **invalid}).status_code, 400)
        self.signup()
        dup = {**self.fields, "username": "other", "email": "VIEWER@example.org"}
        self.assertEqual(self.post("signup", dup).status_code, 400)
        self.post("logout")
        self.assertEqual(self.post("login", {**self.fields, "password": "wrong"}).status_code, 401)
        self.assertEqual(self.post("login", self.fields).status_code, 200)

    def test_refresh_replay_and_logout(self):
        original = self.signup().cookies[COOKIE].value
        rotated = self.post("refresh")
        self.assertEqual(rotated.status_code, 200)
        replacement = rotated.cookies[COOKIE].value
        self.assertNotEqual(original, replacement)
        self.client.cookies[COOKIE] = original
        self.assertEqual(self.post("refresh").status_code, 401)
        self.client.cookies[COOKIE] = replacement
        self.assertEqual(self.client.get("/api/v1/me/").status_code, 200)
        self.assertEqual(self.post("logout").status_code, 204)
        self.assertEqual(self.client.get("/api/v1/me/").status_code, 401)
        self.client.cookies[COOKIE] = replacement
        self.assertEqual(self.post("refresh").status_code, 401)
        self.assertFalse(LoginSession.objects.exists())

    def test_expired_session(self):
        self.signup()
        LoginSession.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.post("refresh").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/me/").status_code, 401)

    def test_auth_posts_require_csrf(self):
        for action in ("signup", "login", "refresh", "logout"):
            r = self.client.post(f"/api/v1/auth/{action}/", self.fields, format="json")
            self.assertEqual(r.status_code, 403)

    def test_credentials_share_a_throttle(self):
        for _ in range(10):
            self.assertEqual(self.post("login").status_code, 400)
        self.assertEqual(self.post("signup", self.fields).status_code, 429)

    def test_inactive_user_loses_access(self):
        self.signup()
        User.objects.update(is_active=False)
        self.assertEqual(self.client.get("/api/v1/me/").status_code, 401)
        self.assertEqual(self.post("refresh").status_code, 401)

    def test_password_change_revokes_access_and_refresh(self):
        self.signup()
        user = User.objects.get()
        user.set_password("Another-Movie-1234!")
        user.save()
        self.assertEqual(self.client.get("/api/v1/me/").status_code, 401)
        self.assertEqual(self.post("refresh").status_code, 401)
