from django.contrib import admin
from django.contrib.auth.models import Permission
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.models import User
from movies.models import Movie
from .models import Rating, Review, ReviewLike, ReviewReport


@override_settings(MOVIE_PROVIDER="demo")
class CommunityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.film = Movie.objects.create(provider="demo", external_id="a", title="Film", language="en")
        cls.base = f"/api/v1/movies/{cls.film.pk}/"
        cls.owner = User.objects.create_user("a", "a@example.org", region="IN")
        cls.viewer = User.objects.create_user("b", "b@example.org", region="US")

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(self.owner)

    def test_anonymous_read_only(self):
        self.client.force_authenticate(None)
        for route in ("reviews/", "community/"):
            self.assertEqual(self.client.get(self.base + route).status_code, 200)
        for route in ("rating/", "review/"):
            self.assertEqual(self.client.put(self.base + route, {}).status_code, 401)
        self.assertEqual(self.client.get("/api/v1/me/ratings/").status_code, 401)

    def test_rating_boundaries_average_update_and_ownership(self):
        path = self.base + "rating/"
        for score in (0, 11, 1.5):
            self.assertEqual(self.client.put(path, {"score": score}, format="json").status_code, 400)
        for score in (1, 10):
            self.assertEqual(self.client.put(path, {"score": score}).json(), {"score": score})
        self.assertEqual(Rating.objects.count(), 1)
        self.client.force_authenticate(self.viewer)
        self.assertEqual(self.client.get(path).status_code, 404)
        self.client.put(path, {"score": 5, "user": self.owner.pk})
        self.assertEqual(self.client.get(self.base + "community/").json()["average"], 7.5)
        self.assertEqual(self.client.get("/api/v1/me/ratings/").json()["results"][0]["score"], 5)
        self.assertEqual(self.client.delete(path).status_code, 204)
        self.assertEqual(Rating.objects.get().score, 10)

    def test_independent_lists(self):
        for name in ("watchlist", "watched"):
            url = f"/api/v1/me/{name}/"
            for _ in range(2):
                self.assertEqual(self.client.put(url + f"{self.film.pk}/").status_code, 204)
            self.assertEqual(self.client.get(url).json()["count"], 1)
        self.client.delete(f"/api/v1/me/watchlist/{self.film.pk}/")
        state = self.client.get(self.base + "community/").json()
        self.assertTrue(state["watched"])
        self.assertFalse(state["watchlist"])
        self.client.force_authenticate(self.viewer)
        self.assertEqual(self.client.get("/api/v1/me/watched/").json()["count"], 0)

    def test_private_pagination_and_provider_boundaries(self):
        for i in range(21):
            movie = Movie.objects.create(provider="demo", external_id=str(i), title=str(i), language="en")
            Rating.objects.create(user=self.owner, movie=movie, score=5)
        other = Movie.objects.create(provider="other", external_id="1", title="Other", language="en")
        Rating.objects.create(user=self.owner, movie=other, score=1)
        url = "/api/v1/me/ratings/"
        first = self.client.get(url).json()
        self.assertEqual(first["count"], 21)
        self.assertEqual(len(first["results"]), 20)
        self.assertEqual(len(self.client.get(url + "?page=2").json()["results"]), 1)
        self.assertEqual(self.client.get(f"/api/v1/movies/{other.pk}/community/").status_code, 404)

    def test_staff_must_have_both_permissions_to_hide_from_report(self):
        review = Review.objects.create(user=self.owner, movie=self.film, text="Reported")
        report = ReviewReport.objects.create(user=self.viewer, review=review, reason="Spam")
        staff = User.objects.create_user("staff", "staff@example.org", region="IN", is_staff=True)
        staff.user_permissions.add(Permission.objects.get(codename="change_reviewreport"))
        browser = APIClient()
        browser.force_login(staff)
        url = "/admin/community/reviewreport/"
        self.assertNotContains(browser.get(url), "hide_and_resolve")
        staff.user_permissions.add(Permission.objects.get(codename="change_review"))
        self.assertContains(browser.get(url), "hide_and_resolve")
        response = browser.post(url, {"action": "hide_and_resolve", "_selected_action": [str(report.pk)]})
        self.assertEqual(response.status_code, 302)
        review.refresh_from_db()
        report.refresh_from_db()
        self.assertEqual(review.status, Review.Status.HIDDEN)
        self.assertEqual(report.status, ReviewReport.Status.RESOLVED)

    def test_review_visibility_reactions_and_moderation(self):
        path = self.base + "review/"
        feed = self.base + "reviews/"
        self.assertEqual(self.client.put(path, {"text": "   "}).status_code, 400)
        for body in ("Old", "New"):
            self.assertEqual(self.client.put(path, {"text": body, "spoiler": True}).status_code, 200)
        item = Review.objects.get()
        self.assertEqual(item.text, "New")
        self.assertTrue(self.client.get(feed).json()["results"][0]["mine"])
        self.client.force_authenticate(self.viewer)
        self.client.delete(path)
        self.assertTrue(Review.objects.exists())
        root = f"/api/v1/reviews/{item.pk}/"
        for _ in range(2):
            self.assertEqual(self.client.put(root + "like/").status_code, 204)
            self.assertEqual(self.client.post(root + "report/", {"reason": "Spam"}).status_code, 204)
        row = self.client.get(feed).json()["results"][0]
        self.assertTrue(row["liked"] and row["reported"] and row["spoiler"])
        self.assertFalse(row["mine"])
        self.assertEqual(row["like_count"], 1)
        self.assertEqual(ReviewReport.objects.count(), 1)
        self.assertNotIn("email", row)
        self.client.delete(root + "like/")
        self.assertFalse(ReviewLike.objects.exists())
        admin.site._registry[ReviewReport].hide_and_resolve(None, ReviewReport.objects.all())
        self.assertEqual(ReviewReport.objects.get().status, "resolved")
        self.assertEqual(self.client.get(feed).json()["count"], 0)
        self.assertEqual(self.client.put(root + "like/").status_code, 404)
        self.client.force_authenticate(self.owner)
        self.client.put(path, {"text": "Edit", "status": "visible"})
        mine = self.client.get("/api/v1/me/reviews/").json()["results"][0]
        self.assertEqual(mine["review"]["status"], "hidden")
        admin.site._registry[Review].restore(None, Review.objects.all())
        self.assertEqual(self.client.get(feed).json()["count"], 1)
        self.client.delete(path)
        self.assertFalse(Review.objects.exists())
        self.assertFalse(ReviewReport.objects.exists())
