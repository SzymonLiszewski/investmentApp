from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

HEADER = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}


@override_settings(
    ENABLE_API_THROTTLING=True,
    REFRESH_COOKIE_SECURE=True,
    CORS_ALLOWED_ORIGINS=["https://app.example"],
)
class ApiSecurityTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.client = APIClient(enforce_csrf_checks=True)

    def test_cookie_lifecycle(self):
        User.objects.create_user(username="alice", password="test-pass")
        login = self.client.post(
            "/api/token/", {"username": "alice", "password": "test-pass"}, **HEADER
        )
        self.assertEqual(login.status_code, 200)
        self.assertEqual(set(login.data), {"access"})
        cookie = login.cookies["refresh"]
        self.assertTrue(cookie["secure"] and cookie["httponly"])
        self.assertEqual(cookie["path"], "/api/token/")
        url = "/api/token/refresh/"
        self.assertEqual(self.client.post(url).status_code, 403)
        refreshed = self.client.post(url, **HEADER)
        self.assertEqual(refreshed.status_code, 200)
        self.assertEqual(set(refreshed.data), {"access"})
        rotated = refreshed.cookies["refresh"].value
        self.assertNotEqual(cookie.value, rotated)
        self.client.cookies["refresh"] = cookie.value
        self.assertEqual(self.client.post(url, **HEADER).status_code, 401)
        self.client.cookies["refresh"] = rotated
        self.assertEqual(self.client.post("/api/token/logout/", **HEADER).status_code, 204)
        self.client.cookies["refresh"] = rotated
        self.assertEqual(self.client.post(url, **HEADER).status_code, 401)

    def test_cors(self):
        for origin in ["https://app.example", "https://other.example"]:
            response = self.client.options(
                "/api/token/", HTTP_ORIGIN=origin, HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST"
            )
            self.assertEqual(
                response.get("Access-Control-Allow-Origin"),
                origin if origin == "https://app.example" else None,
            )

    def test_login_limit(self):
        for _ in range(5):
            self.assertEqual(self.client.post("/api/token/", **HEADER).status_code, 400)
        self.assertEqual(self.client.post("/api/token/", **HEADER).status_code, 429)

    def test_predict_limits_and_switch(self):
        url = "/api/analytics/predict/AAPL/?model=bad"
        for _ in range(5):
            self.assertEqual(self.client.get(url).status_code, 400)
        limited = self.client.get(url)
        self.assertEqual(limited.status_code, 429)
        self.assertIn("Retry-After", limited)
        with self.settings(ENABLE_API_THROTTLING=False):
            self.assertEqual(self.client.get(url).status_code, 400)
        self.client.force_authenticate(User.objects.create_user(username="bob"))
        for _ in range(15):
            self.assertEqual(self.client.get(url).status_code, 400)
        self.assertEqual(self.client.get(url).status_code, 429)

    def test_invalid_ranges(self):
        for url in ["/api/stock/AAPL/", "/api/analytics/predict/AAPL/"]:
            for start, end in [("2024-01-02", "2024-01-01"), ("2000-01-01", "2024-01-01")]:
                self.assertEqual(
                    self.client.get(url, {"start": start, "end": end}).status_code, 400
                )

    @override_settings(USE_MOCK_DATA_FETCHER=True)
    @patch("analytics.views.sarima_forecast", return_value=[])
    def test_only_cache_misses_charge_sarima_fit(self, fit):
        url = "/api/analytics/predict/AAPL/?model=sarima"
        for _ in range(2):
            self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.get(url.replace("AAPL", "MSFT")).status_code, 429)
        fit.assert_called_once()

    def test_global_limit_is_per_ip_and_ignores_untrusted_forwarded_headers(self):
        url = "/api/assets/"
        for _ in range(60):
            self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.get(url, HTTP_X_FORWARDED_FOR="192.0.2.1").status_code, 429)
        self.assertEqual(self.client.get(url, REMOTE_ADDR="192.0.2.2").status_code, 200)

    def test_registration_limit_is_independent_of_login(self):
        for _ in range(5):
            self.assertEqual(self.client.post("/api/user/register/").status_code, 400)
        self.assertEqual(self.client.post("/api/user/register/").status_code, 429)
        self.assertEqual(self.client.post("/api/token/", **HEADER).status_code, 400)
