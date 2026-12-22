from unittest.mock import patch

from django.db import OperationalError
from django.test import TestCase
from django.urls import reverse


class ApiTests(TestCase):
    def test_public_health_check(self):
        response = self.client.get("/api/v1/health/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_database_failure_does_not_expose_details(self):
        with patch("config.views.connection.cursor", side_effect=OperationalError("private")):
            response = self.client.get(reverse("health"))
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "unavailable"})

    def test_public_docs_describe_health(self):
        self.assertEqual(self.client.get(reverse("docs")).status_code, 200)
        schema = self.client.get(reverse("schema"), {"format": "json"})
        self.assertEqual(schema.status_code, 200)
        self.assertIn("/api/v1/health/", schema.json()["paths"])
