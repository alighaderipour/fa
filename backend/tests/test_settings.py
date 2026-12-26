"""Isolated settings tests.

Each probe runs in a subprocess with a minimal, explicit environment so the
developer's shell or local backend/.env cannot influence the assertions:
django-environ never overrides variables that already exist in the process
environment, and every variable asserted on is injected here.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent

PROBE_SCRIPT = """
import json
import os

os.environ["DJANGO_SETTINGS_MODULE"] = os.environ["PROBE_SETTINGS_MODULE"]

# Genuine dotenv isolation: backend/.env is never loaded inside probes.
# Every value the assertions depend on is injected explicitly by run_probe().
import environ

environ.Env.read_env = lambda *args, **kwargs: None

import django

django.setup()

from django.conf import settings

print(json.dumps({
    "DEBUG": settings.DEBUG,
    "SESSION_COOKIE_SECURE": settings.SESSION_COOKIE_SECURE,
    "CSRF_COOKIE_SECURE": settings.CSRF_COOKIE_SECURE,
    "SESSION_COOKIE_HTTPONLY": settings.SESSION_COOKIE_HTTPONLY,
    "CSRF_COOKIE_HTTPONLY": settings.CSRF_COOKIE_HTTPONLY,
    "SESSION_COOKIE_SAMESITE": settings.SESSION_COOKIE_SAMESITE,
    "CSRF_COOKIE_SAMESITE": settings.CSRF_COOKIE_SAMESITE,
    "SESSION_COOKIE_DOMAIN": settings.SESSION_COOKIE_DOMAIN,
    "CSRF_COOKIE_DOMAIN": settings.CSRF_COOKIE_DOMAIN,
}))
"""


def _base_env():
    env = {
        "SYSTEMROOT": os.environ.get("SYSTEMROOT", r"C:\Windows"),
        "PATH": os.environ.get("PATH", ""),
        "PYTHONIOENCODING": "utf-8",
    }
    for name in ("TEMP", "TMP"):
        if name in os.environ:
            env[name] = os.environ[name]
    return env


BASE_ENV = _base_env()

DEFAULTS = {
    "SECRET_KEY": "settings-test-secret",
    "DEBUG": "False",
    "ALLOWED_HOSTS": "testserver",
    "CSRF_TRUSTED_ORIGINS": "http://testserver",
    "DATABASE_URL": "mysql://fa_dev:fa-dev-only@127.0.0.1:3307/fa",
    "SESSION_COOKIE_SECURE": "False",
}


def run_probe(settings_module, overrides=None):
    env = dict(BASE_ENV)
    env.update(DEFAULTS)
    env["PROBE_SETTINGS_MODULE"] = settings_module
    if overrides:
        env.update(overrides)
    return subprocess.run(
        [sys.executable, "-c", PROBE_SCRIPT],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def probe_settings(result):
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_development_debug_true():
    settings = probe_settings(run_probe("config.settings.development"))
    assert settings["DEBUG"] is True


def test_production_debug_false():
    settings = probe_settings(run_probe("config.settings.production"))
    assert settings["DEBUG"] is False


def test_production_secure_cookies():
    settings = probe_settings(run_probe("config.settings.production"))
    assert settings["SESSION_COOKIE_SECURE"] is True
    assert settings["CSRF_COOKIE_SECURE"] is True


def test_cookie_flags():
    settings = probe_settings(run_probe("config.settings.development"))
    assert settings["SESSION_COOKIE_HTTPONLY"] is True
    assert settings["CSRF_COOKIE_HTTPONLY"] is False
    assert settings["SESSION_COOKIE_SAMESITE"] == "Lax"
    assert settings["CSRF_COOKIE_SAMESITE"] == "Lax"
    assert settings["SESSION_COOKIE_DOMAIN"] is None
    assert settings["CSRF_COOKIE_DOMAIN"] is None


def test_production_refuses_dev_secret():
    result = run_probe(
        "config.settings.production",
        {"SECRET_KEY": "dev-secret-change-me-in-local-dev"},
    )
    assert result.returncode != 0
    assert "SECRET_KEY must be set for production" in result.stderr


def test_production_ignores_insecure_env():
    settings = probe_settings(
        run_probe("config.settings.production", {"SESSION_COOKIE_SECURE": "False"})
    )
    assert settings["SESSION_COOKIE_SECURE"] is True
    assert settings["CSRF_COOKIE_SECURE"] is True


def test_development_does_not_inherit_production_defaults():
    settings = probe_settings(
        run_probe("config.settings.development", {"SESSION_COOKIE_SECURE": "True"})
    )
    assert settings["SESSION_COOKIE_SECURE"] is False
    assert settings["CSRF_COOKIE_SECURE"] is False
