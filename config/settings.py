"""
Django settings for the Weather-Aware Truck Routing project.

Environment-specific values are read from the .env file next to manage.py.
See .env.example for the variable names.
"""

from decimal import Decimal
from pathlib import Path

import environ
from django.core.exceptions import ImproperlyConfigured
from django.utils.dateparse import parse_datetime

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env()
# Variables already set in the shell take priority over the .env file.
environ.Env.read_env(BASE_DIR / ".env")


# Core

SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = env.bool("DJANGO_DEBUG", default=False)

ALLOWED_HOSTS = env.list(
    "DJANGO_ALLOWED_HOSTS",
    default=["localhost", "127.0.0.1"],
)

# With DEBUG on, Django accepts localhost automatically.
# Add host names here before running with DEBUG off.
ALLOWED_HOSTS = env.list(
    "DJANGO_ALLOWED_HOSTS",
    default=["localhost", "127.0.0.1"],
)


# Applications
#
# django.contrib.admin, auth, contenttypes and sessions are left out on purpose:
# they need their own tables, and this project must not create tables in the
# existing database.

INSTALLED_APPS = [
    "corsheaders",
    "rest_framework",
    "drf_spectacular",
    "engine",
    "Restful_api",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",  # must come before CommonMiddleware
    "django.middleware.common.CommonMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
# Needed only by the Swagger page.
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
    }
]

WSGI_APPLICATION = "config.wsgi.application"


# Addresses of the React frontend that browsers may call the API from.
# Optional in .env, comma-separated. The default is the Vite development server.
CORS_ALLOWED_ORIGINS = env.list(
    "CORS_ALLOWED_ORIGINS",
    default=["http://localhost:5173", "http://127.0.0.1:5173"],
)


# Database (existing PostgreSQL database on Neon)

if not env("DATABASE_URL", default=""):
    raise ImproperlyConfigured(
        "DATABASE_URL is empty. Put your Neon connection string in the .env file."
    )

DATABASES = {"default": env.db("DATABASE_URL")}

# Neon's "-pooler" hosts use PgBouncer transaction pooling, which does not
# support server-side cursors. This setting is also safe for direct hosts.
DATABASES["default"]["DISABLE_SERVER_SIDE_CURSORS"] = True

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# Django REST Framework
#
# DRF's default authentication and browsable API depend on django.contrib.auth,
# which is not installed (see INSTALLED_APPS).

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "UNAUTHENTICATED_USER": None,
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "EXCEPTION_HANDLER": "Restful_api.Endpoints.error_handler.handle_error",
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Weather-Aware Truck Routing API",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "SWAGGER_UI_DIST": "https://cdn.jsdelivr.net/npm/swagger-ui-dist@5.36.0",
}


# External providers

GEONAMES_BASE_URL = env("GEONAMES_BASE_URL")
GEONAMES_USERNAME = env("GEONAMES_USERNAME")
OSRM_BASE_URL = env("OSRM_BASE_URL")
OPEN_METEO_BASE_URL = env("OPEN_METEO_BASE_URL")

# Optional in .env. Open-Meteo rejects URLs over about 8 KB (HTTP 414), which is
# roughly 350 locations, so longer trips are split into several requests.
EXTERNAL_API_TIMEOUT_SECONDS = env.float("EXTERNAL_API_TIMEOUT_SECONDS", default=30.0)
OPEN_METEO_MAX_LOCATIONS_PER_REQUEST = env.int(
    "OPEN_METEO_MAX_LOCATIONS_PER_REQUEST", default=300
)


# Route ranking

# Optional in .env. Largest share of a route's miles that may have no complete
# forecast. A route above it cannot be recommended.
MAX_MISSING_FORECAST_PERCENT = Decimal(env("MAX_MISSING_FORECAST_PERCENT", default="5"))


# All optional in .env. OSRM's own alternatives and the routes through waypoints must
# keep these limits. Both percentages and the tolerance are the agreed values.
ROUTE_MAX_EXTRA_TIME_PERCENT = Decimal(env("ROUTE_MAX_EXTRA_TIME_PERCENT", default="25"))
ROUTE_MAX_SIMILARITY_PERCENT = Decimal(env("ROUTE_MAX_SIMILARITY_PERCENT", default="70"))
ROUTE_SIMILARITY_TOLERANCE_MILES = env.float("ROUTE_SIMILARITY_TOLERANCE_MILES", default=5)
# Miles that a route may drive twice on the same road.
ROUTE_MAX_BACKTRACK_MILES = env.float("ROUTE_MAX_BACKTRACK_MILES", default=3)
# Extra OSRM requests per trip. 0 turns the search off.
ROUTE_MAX_WAYPOINT_REQUESTS = env.int("ROUTE_MAX_WAYPOINT_REQUESTS", default=6)
# The public OSRM server allows one request per second.
OSRM_SECONDS_BETWEEN_REQUESTS = env.float("OSRM_SECONDS_BETWEEN_REQUESTS", default=1)


def _optional_moment(name):
    """Read a date and time with its time zone, or None when it is not set."""
    text = env(name, default="")
    if not text:
        return None
    moment = parse_datetime(text)
    if moment is None or moment.tzinfo is None:
        raise ImproperlyConfigured(f"{name} must look like 2026-12-31T18:00:00Z.")
    return moment


# When the current ranking rules went live. Trips saved before it are shown as
# planned under the previous rules. While it is empty, that is every trip.
RANKING_RULES_SINCE = _optional_moment("RANKING_RULES_SINCE")


# Internationalization
OPEN_METEO_PROXY_URL = env("OPEN_METEO_PROXY_URL")

OPEN_METEO_PROXY_SECRET = env("OPEN_METEO_PROXY_SECRET")
LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True
