from unittest.mock import patch

from django.db import OperationalError
from django.test import TestCase, override_settings
from redis.exceptions import TimeoutError as RedisTimeout

REDIS = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": "redis://redis:6379/1",
    }
}


@override_settings(ENABLE_API_THROTTLING=True)
class HealthTests(TestCase):
    @override_settings(CACHES=REDIS)
    @patch("backend.health.Redis.from_url")
    def test_liveness_skips_dependencies_and_quotas(self, redis):
        with self.assertNumQueries(0):
            for _ in range(61):
                response = self.client.get("/health/")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json(), {"status": "ok"})
        redis.assert_not_called()

    @patch("backend.health.Redis.from_url")
    def test_ready_without_redis(self, redis):
        response = self.client.get("/health/ready/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ready"})
        self.assertIn("no-store", response["Cache-Control"])
        redis.assert_not_called()

    @override_settings(CACHES=REDIS)
    @patch("backend.health.Redis.from_url")
    def test_redis_ping_and_timeout(self, redis):
        ping = redis.return_value.__enter__.return_value.ping
        self.assertEqual(self.client.get("/health/ready/").status_code, 200)
        ping.assert_called_once_with()
        ping.side_effect = RedisTimeout("internal details")
        self.assert_unavailable()

    @patch("backend.health.check_database", side_effect=OperationalError("internal details"))
    def test_database_down(self, check_database):
        self.assert_unavailable()
        check_database.assert_called_once_with()

    def assert_unavailable(self):
        with self.assertLogs("backend.health", "ERROR"):
            response = self.client.get("/health/ready/")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "unavailable"})
        self.assertEqual(self.client.get("/health/").status_code, 200)

    def test_probes_are_read_only(self):
        for path in ("/health/", "/health/ready/"):
            self.assertEqual(self.client.head(path).status_code, 200)
            self.assertEqual(self.client.post(path).status_code, 405)
