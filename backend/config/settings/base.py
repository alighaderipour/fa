"""Shared settings for all environments.

Authoritative references (Phase 0 v2.6.2):
- docs/DEPLOYMENT.md section 2 (settings and environment).
- docs/ARCHITECTURE.md section 6 (security).
"""

from pathlib import Path
import environ

env = environ.Env(
    DEBUG=(bool, False),
    SESSION_COOKIE_SECURE=(bool, True),
)

BASE_DIR = Path(__file__).resolve().parent.parent.parent

# Environment file: backend/.env is ignored by Git; .env.example is committed.
environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("SECRET_KEY")
DEBUG = env.bool("DEBUG")

ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["fafashirini.ir"])
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=["https://fafashirini.ir"])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "apps.accounts",
    "apps.health",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": env.db("DATABASE_URL", default="mysql://fa:fa@127.0.0.1:3307/fa"),
}

DATABASES["default"]["OPTIONS"] = {
    "charset": "utf8mb4",
    "init_command": "SET sql_mode='STRICT_TRANS_TABLES'",
}
DATABASES["default"]["CONN_MAX_AGE"] = 60

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "fa"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Q6: session cookie security (production values overridden in production.py)
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = env.bool("SESSION_COOKIE_SECURE")

# Q6: CSRF cookie must be JavaScript-readable
CSRF_COOKIE_HTTPONLY = False
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = env.bool("SESSION_COOKIE_SECURE")
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS")

# Custom user model -> physical table accounts_user (DATABASE_SCHEMA.md section 1)
AUTH_USER_MODEL = "accounts.User"

# Rest framework: session auth + CSRF (Q6). Default permission IsAuthenticated;
# /api/v1/health/ overrides to AllowAny. Error-envelope handler deferred to Phase 1B.
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "UNAUTHENTICATED_USER": None,
}

# Approved Phase 0 v2.6.2 runtime settings (unused until Phase 1B; kept documented)
ORDER_PAYMENT_WINDOW_MINUTES = env.int("ORDER_PAYMENT_WINDOW_MINUTES", default=60)
ZARINPAL_MERCHANT_ID = env("ZARINPAL_MERCHANT_ID", default="")
ZARINPAL_SANDBOX = env.bool("ZARINPAL_SANDBOX", default=False)
PAYMENT_MAX_VERIFY_ATTEMPTS = env.int("PAYMENT_MAX_VERIFY_ATTEMPTS", default=5)
PAYMENT_MAX_MANUAL_RETRIES = env.int("PAYMENT_MAX_MANUAL_RETRIES", default=3)
PAYMENT_MAX_CLAIMS_PER_MANUAL_AUTHORIZATION = env.int(
    "PAYMENT_MAX_CLAIMS_PER_MANUAL_AUTHORIZATION", default=3
)
PAYMENT_MAX_LATE_CLAIMS = env.int("PAYMENT_MAX_LATE_CLAIMS", default=3)
PAYMENT_VERIFY_LEASE_SECONDS = env.int("PAYMENT_VERIFY_LEASE_SECONDS", default=120)
PAYMENT_AUTHORITY_SAFETY_WINDOW_MINUTES = env.int(
    "PAYMENT_AUTHORITY_SAFETY_WINDOW_MINUTES", default=30
)
PAYMENT_EXPIRED_RECONCILE_WINDOW_DAYS = env.int(
    "PAYMENT_EXPIRED_RECONCILE_WINDOW_DAYS", default=7
)

DJANGO_ADMIN_PATH = env.str("DJANGO_ADMIN_PATH", default="django-admin")
