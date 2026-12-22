import time
import urllib.parse
from unittest import mock

import jwt
from django.test import TestCase, override_settings

from .models import LoginSession, User
from .views import COOKIE

CLIENT_ID = "test-client.apps.googleusercontent.com"


def id_token(**overrides):
    claims = {"iss": "https://accounts.google.com", "aud": CLIENT_ID, "exp": int(time.time()) + 300,
              "sub": "123", "email": "Viewer@Gmail.com", "email_verified": True, "given_name": "Vee"}
    claims.update(overrides)
    return jwt.encode(claims, "unused", algorithm="HS256")


@override_settings(GOOGLE_CLIENT_ID=CLIENT_ID, GOOGLE_CLIENT_SECRET="secret", GOOGLE_REDIRECT_URI="")
class GoogleLoginTests(TestCase):
    def start(self, **params):
        response = self.client.get("/api/v1/auth/google/", {"region": "US", "next": "/movies/5", **params})
        self.assertEqual(response.status_code, 302)
        query = urllib.parse.parse_qs(urllib.parse.urlparse(response["Location"]).query)
        return query

    def callback(self, token, state=None):
        query = self.start()
        with mock.patch("accounts.google.exchange_code", return_value={"id_token": token}):
            return self.client.get("/api/v1/auth/google/callback/",
                                   {"code": "abc", "state": state or query["state"][0]})

    def test_redirects_to_google_with_client_id(self):
        query = self.start()
        self.assertEqual(query["client_id"], [CLIENT_ID])
        self.assertEqual(query["redirect_uri"], ["http://testserver/api/v1/auth/google/callback/"])
        self.assertIn("openid", query["scope"][0])

    def test_new_user_is_created_and_signed_in(self):
        response = self.callback(id_token())
        self.assertEqual(response["Location"], "/favourites")
        user = User.objects.get(email="viewer@gmail.com")
        self.assertEqual((user.username, str(user.region)), ("viewer", "US"))
        self.assertFalse(user.has_usable_password())
        self.assertIn(COOKIE, response.cookies)
        self.assertEqual(LoginSession.objects.filter(user=user).count(), 1)

    def test_existing_email_signs_in_to_that_account(self):
        existing = User.objects.create_user("viewer", "viewer@gmail.com", "x", region="IN")
        response = self.callback(id_token())
        self.assertEqual(response["Location"], "/movies/5")
        self.assertEqual(User.objects.count(), 1)
        self.assertTrue(LoginSession.objects.filter(user=existing).exists())

    def test_username_collision_gets_suffix(self):
        User.objects.create_user("viewer", "other@example.org", "x", region="IN")
        self.callback(id_token())
        self.assertTrue(User.objects.filter(username="viewer2", email="viewer@gmail.com").exists())

    def test_rejects_wrong_state(self):
        response = self.callback(id_token(), state="forged")
        self.assertIn("google_error", response["Location"])
        self.assertFalse(User.objects.exists())

    def test_rejects_token_for_other_app(self):
        response = self.callback(id_token(aud="someone-else"))
        self.assertIn("google_error", response["Location"])
        self.assertNotIn(COOKIE, response.cookies)

    def test_rejects_unverified_email(self):
        response = self.callback(id_token(email_verified=False))
        self.assertIn("google_error", response["Location"])
        self.assertFalse(User.objects.exists())

    def test_next_must_be_local_path(self):
        User.objects.create_user("v", "viewer@gmail.com", "x", region="IN")
        for unsafe in ("//evil.example", "https://evil.example"):
            query = self.start(next=unsafe)
            with mock.patch("accounts.google.exchange_code", return_value={"id_token": id_token()}):
                response = self.client.get("/api/v1/auth/google/callback/",
                                           {"code": "c", "state": query["state"][0]})
            self.assertEqual(response["Location"], "/profile")

    @override_settings(GOOGLE_CLIENT_ID="", GOOGLE_CLIENT_SECRET="")
    def test_not_configured(self):
        response = self.client.get("/api/v1/auth/google/")
        self.assertIn("google_error", response["Location"])
