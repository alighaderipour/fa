"""CSRF cookie and enforcement tests.

The probe view and URLconf in this module are test-only; nothing here is
reachable from the production URL configuration.
"""
from django.http import HttpResponse
from django.test import Client, TestCase, override_settings
from django.urls import path, reverse
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_POST

from apps.health.views import csrf_token


@csrf_protect
@require_POST
def csrf_probe_view(request):
    """Test-only view: proves CSRF enforcement without a production endpoint."""
    return HttpResponse("ok")


urlpatterns = [
    path("test-only/csrf-probe/", csrf_probe_view),
    path("api/v1/csrf/", csrf_token),
]


class CsrfCookieTests(TestCase):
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


@override_settings(ROOT_URLCONF="tests.test_csrf")
class CsrfEnforcementTests(TestCase):
    url = "/test-only/csrf-probe/"

    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)

    def test_post_without_token_is_rejected(self):
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 403)

    def test_post_with_cookie_but_without_header_is_rejected(self):
        self.client.get("/api/v1/csrf/")
        self.assertIn("csrftoken", self.client.cookies)
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 403)

    def test_post_with_cookie_and_header_succeeds(self):
        self.client.get("/api/v1/csrf/")
        token = self.client.cookies["csrftoken"].value
        response = self.client.post(self.url, headers={"X-CSRFToken": token})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"ok")
