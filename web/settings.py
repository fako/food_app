import os
import sys
from datetime import timedelta
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(Path("/workspaces/secrets/foopp/.env"))
load_dotenv(BASE_DIR / ".env")


def environment_list(name: str) -> list[str]:
    return [value for value in os.environ.get(name, "").split(",") if value]


# Both come from the workspace's own .env, which the installation writes: debug pages on a hub, where
# agents work, and never on a vps.
SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]
DEBUG = os.environ.get("DJANGO_DEBUG") == "1"
ALLOWED_HOSTS = [
    "127.0.0.1",
    # The leading dot matches every name under localhost, which covers the internal name other
    # containers reach this runtime by through the /r/ router: "foopp.<runtime>.localhost".
    ".localhost",
    # The names browsers use, which management passes to the runtime process: the workspace's name
    # under the installation's zone, exposures, and any customer domains.
    *environment_list("PUBLIC_HOSTS"),
]
CSRF_TRUSTED_ORIGINS = environment_list("PUBLIC_ORIGINS")
# TLS ends at the installation's edge, which says so in this header.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = True
USE_X_FORWARDED_PORT = True

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "whitenoise.runserver_nostatic",
    "django.contrib.staticfiles",
    "django_htmx",
    "common",
    "foods",
    "recipes",
    "diary",
    "weights",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django_htmx.middleware.HtmxMiddleware",
    "common.middleware.BrowserTimezoneMiddleware",
]

ROOT_URLCONF = "web.urls"

TEMPLATES = [
    # Application pages are Jinja2 templates with the .htmx extension, found in <app>/htmx/ directories.
    {
        "BACKEND": "django.template.backends.jinja2.Jinja2",
        "DIRS": [],
        "APP_DIRS": False,
        "OPTIONS": {
            "environment": "common.jinja2.environment",
        },
    },
    # Django templates stay available for the admin.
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

WSGI_APPLICATION = "web.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("POSTGRES_DB", "foopp"),
        "USER": os.environ.get("POSTGRES_USER", "foopp"),
        "PASSWORD": os.environ.get("POSTGRES_PASSWORD", ""),
        "HOST": os.environ.get("POSTGRES_HOST", "127.0.0.1"),
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
        "CONN_MAX_AGE": 60,
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]


LOGIN_URL = "/login/"
LOGIN_REDIRECT_URL = "/"
# Logging food is something people do daily on their phone, so sessions last long.
SESSION_COOKIE_AGE = 60 * 60 * 24 * 90


LANGUAGE_CODE = "en-us"

# The browser reports its own time zone through a cookie (see common.middleware), so "today" in the diary is the
# user's today. This is only the fallback for requests without that cookie.
TIME_ZONE = "UTC"

USE_I18N = True

USE_TZ = True


STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# WhiteNoise serves static files from the web runtime, compressed and with a hash of their content in the name
# (app.3f2a1b9c0d4e.css), so browsers can cache them for good and still get a changed file right away.
# Hashed names need the manifest that collectstatic writes. Django uses the plain names while DEBUG is on.
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
if sys.argv[1:2] == ["test"]:
    # Tests render pages without running collectstatic first, so there is no manifest
    STORAGES["staticfiles"] = {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# Email, from the installation's SMTP server when it has one, else printed to the console.
EMAIL_HOST = os.environ.get("EMAIL_HOST", "")
if EMAIL_HOST:
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_PORT = int(os.environ.get("EMAIL_PORT") or 25)
    EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
    EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
    EMAIL_USE_TLS = EMAIL_PORT == 587
    EMAIL_USE_SSL = EMAIL_PORT == 465
else:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

PUBLIC_BASE_URL = os.environ.get("PUBLIC_URL", "").rstrip("/")


# Nutrition estimation fills in data gaps for food items. Estimators are strategies, see foods.nutrition.
# Without an API key the app works fine, it just won't offer to estimate.
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY") or None
# Datagrowth's own variable name for the Anthropic key, read here so the code can pass it on explicitly
ANTHROPIC_API_KEY = os.environ.get("DATAGROWTH_ANTHROPIC_API_KEY") or None
NUTRITION_ESTIMATOR = os.environ.get("NUTRITION_ESTIMATOR") or (
    "anthropic" if ANTHROPIC_API_KEY else "openai" if OPENAI_API_KEY else "none"
)
# The background job that lets Claude Haiku fill in missing values (foods.autofill): how many foods per run,
# and how long a food it could not answer for waits before it is asked about again
NUTRITION_FILL_BATCH_SIZE = 25
NUTRITION_FILL_RETRY_AFTER = timedelta(days=1)

# Datagrowth performs the LLM calls and caches their responses on disk, so the same question is asked only once.
DATAGROWTH_OPENAI_API_KEY = OPENAI_API_KEY
DATAGROWTH_STORAGE_DIRECTORIES = {
    "tmp": str(BASE_DIR / "data" / "tmp"),
    "data": str(BASE_DIR / "data" / "datagrowth"),
    "snapshots": str(BASE_DIR / "data" / "snapshots"),
    "templates": str(BASE_DIR / "foods" / "prompts"),
    "project": None,
}


# Celery runs background jobs (web/celery.py). Its worker starts beat itself, which queues the periodic jobs below.
CELERY_BEAT_SCHEDULE = {
    "fill-missing-nutrition": {
        "task": "foods.tasks.fill_missing_nutrition",
        "schedule": 5 * 60,
        # A run that waited in the queue until the next one is due is dropped, so runs don't pile up
        "options": {"expires": 5 * 60},
    },
}
CELERY_BEAT_SCHEDULE_FILENAME = str(BASE_DIR / "data" / "celerybeat-schedule")
