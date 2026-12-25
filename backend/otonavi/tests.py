from unittest.mock import patch

from django.db import OperationalError
from rest_framework import status
from rest_framework.test import APITestCase


class HealthTests(APITestCase):
    def test_reports_connection_to_sqlite(self):
        response = self.client.get("/api/health/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json(), {"status": "ok", "database": "ok"})
        self.assertEqual(response["Cache-Control"], "no-store")

    def test_database_failure_returns_service_unavailable(self):
        with patch("otonavi.views.connection.cursor", side_effect=OperationalError):
            response = self.client.get("/api/health/")

        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(
            response.json(),
            {"status": "unavailable", "database": "unavailable"},
        )
        self.assertEqual(response["Cache-Control"], "no-store")

    def test_post_is_not_allowed(self):
        response = self.client.post("/api/health/", {})

        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
