from django.test import Client, TestCase
from django.urls import reverse


class HealthTests(TestCase):
    def test_health_ok(self):
        client = Client()
        response = client.get(reverse("health"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")

    def test_csrf_endpoint_sets_js_readable_cookie(self):
        """GET /api/v1/csrf/ sets JS-readable CSRF cookie; no session cookie."""
        client = Client(enforce_csrf_checks=True)
        response = client.get(reverse("csrf"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("csrftoken", response.cookies)
        csrf_cookie = response.cookies["csrftoken"]
        self.assertFalse(csrf_cookie["httponly"])
        self.assertEqual(csrf_cookie["samesite"], "Lax")
        self.assertIsNone(response.cookies.get("sessionid"))