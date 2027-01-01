"""Regression tests for application security controls."""

import unittest
import os
from unittest.mock import patch

from backend import app as app_module


class SecurityControlTests(unittest.TestCase):
    def setUp(self):
        app_module._request_log.clear()
        self.client = app_module.app.test_client()

    def test_security_headers_and_local_cors_allowlist(self):
        response = self.client.get("/api/health", headers={"Origin": "http://localhost:5500"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response.headers["X-Frame-Options"], "DENY")
        self.assertIn("default-src 'self'", response.headers["Content-Security-Policy"])
        self.assertEqual(response.headers["Access-Control-Allow-Origin"], "http://localhost:5500")

        disallowed = self.client.get("/api/health", headers={"Origin": "https://example.com"})
        self.assertNotIn("Access-Control-Allow-Origin", disallowed.headers)

    def test_api_responses_are_not_cached(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_body_limit_rejects_oversized_json(self):
        response = self.client.post(
            "/api/analyze",
            data='{"message":"' + ("x" * 20_000) + '"}',
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 413)

    def test_analyze_rate_limit_returns_429(self):
        body = {"message": "A request that is valid but cannot call Gemini locally."}
        with patch.object(app_module, "analyze_message", side_effect=app_module.AIServiceNotConfiguredError()):
            for _ in range(app_module.ANALYZE_RATE_LIMIT):
                self.client.post("/api/analyze", json=body)
            response = self.client.post("/api/analyze", json=body)
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.headers["Retry-After"], "60")

    def test_missing_gemini_configuration_does_not_expose_credentials(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}, clear=False):
            response = self.client.post("/api/analyze", json={"message": "A valid request."})
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("GEMINI_API_KEY", response.get_data(as_text=True))
