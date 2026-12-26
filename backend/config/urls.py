"""URL configuration.

Django serves API and Django Admin only. The Vue SPA is served by Vite in
development and by Nginx in production (single origin, Q8a).
"""
from django.conf import settings
from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    path("api/v1/", include("apps.health.urls")),
    path(f"{settings.DJANGO_ADMIN_PATH}/", admin.site.urls),
]