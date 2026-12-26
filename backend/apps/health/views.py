"""Health views.

Q6: session+CSRF. AllowAny for health.
"""
from django.db import connection
from django.db.utils import OperationalError
from django.http import JsonResponse
from django.views.decorators.csrf import ensure_csrf_cookie


def health(request):
    """Basic health check: 200 if DB reachable, 503 otherwise."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        return JsonResponse(
            {"status": "ok", "database": "ok", "version": "1.0"}
        )
    except OperationalError:
        return JsonResponse(
            {"status": "degraded", "database": "error", "version": "1.0"},
            status=503,
        )


@ensure_csrf_cookie
def csrf_token(request):
    """GET /api/v1/csrf/ - issue the JS-readable CSRF cookie (Q6)."""
    return JsonResponse({"detail": "CSRF cookie set"})