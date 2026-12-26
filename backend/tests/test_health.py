from django.test import Client, TestCase
from django.urls import reverse


class HealthTests(TestCase):
    def test_health_ok(self):
        client = Client()
        response = client.get(reverse("health"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")
