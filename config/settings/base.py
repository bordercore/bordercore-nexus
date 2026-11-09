# Django settings for bordercore project.

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from django.core.exceptions import ImproperlyConfigured


def require_setting(value: str, name: str) -> str:
    """Return ``value`` unchanged, or raise if it is empty.

    Used by the production settings to fail fast at startup rather than booting
    with a missing secret (e.g. an unset SECRET_KEY, which would silently weaken
    every signing operation).
    """
    if not value:
        raise ImproperlyConfigured(f"{name} environment variable must be set")
    return value

BASE_DIR = Path(__file__).resolve().parent.parent.parent

PROJECT_DIR = BASE_DIR / "bordercore"

sys.path.insert(0, str(PROJECT_DIR / "apps"))
sys.path.insert(0, str(PROJECT_DIR / "lib"))

# Read secrets env file and populate the environment

load_dotenv("{}/config/settings/secrets.env".format(BASE_DIR))

ADMINS = (
    ("F. Jerrell Schivers", "jerrell@bordercore.com"),
)

MANAGERS = ADMINS

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": "bordercore",
        "USER": os.environ.get("DATABASE_USER", "bordercore"),
        "HOST": os.environ.get("DATABASE_HOST", "localhost"),
        "PASSWORD": os.environ.get("DATABASE_PASSWORD", ""),
        "PORT": "",
        "OPTIONS": {
            "application_name": "Django Prod",
            "pool": {
                "min_size": 2,
                "max_size": 4,
                "timeout": 10,
            }
        },
    }
}

DEFAULT_AUTO_FIELD = "django.db.models.AutoField"

# Opt-in to Django 6.0's default HTTPS scheme for URL fields now so that forms
# that rely on the default URLField configuration do not emit transitional
# warnings during tests.
FORMS_URLFIELD_ASSUME_HTTPS = True

# Local time zone for this installation. Choices can be found here:
# http://en.wikipedia.org/wiki/List_of_tz_zones_by_name
# although not all choices may be available on all operating systems.
# In a Windows environment this must be set to your system time zone.
TIME_ZONE = "America/New_York"

# Language code for this installation. All choices can be found here:
# http://www.i18nguy.com/unicode/language-identifiers.html
LANGUAGE_CODE = "en-us"

# If you set this to False, Django will make some optimizations so as not
# to load the internationalization machinery.
USE_I18N = True

# If you set this to False, Django will not use timezone-aware datetimes.
USE_TZ = True

FILE_UPLOAD_PERMISSIONS = 0o664

# Make this unique, and don't share it with anybody.
SECRET_KEY = os.environ.get("SECRET_KEY", "")

GOOGLE_API_KEY = os.environ.get("GOOGLE_API_KEY", "")
REDDIT_CLIENT_ID = os.environ.get("REDDIT_CLIENT_ID", "")
REDDIT_CLIENT_SECRET = os.environ.get("REDDIT_CLIENT_SECRET", "")

AWS_STORAGE_BUCKET_NAME = "bordercore-blobs"
AWS_BUCKET_NAME_MUSIC = "bordercore-music"
INDEX_BLOB_TOPIC_ARN = "arn:aws:sns:us-east-1:192218769908:IndexBlob"
CREATE_COLLECTION_THUMBNAIL_TOPIC_ARN = "arn:aws:sns:us-east-1:192218769908:CreateCollectionThumbnail"
SNS_TOPIC_ARN = "arn:aws:sns:us-east-1:192218769908:chromda"

os.environ["AWS_DEFAULT_REGION"] = "us-east-1"

# Set this to silence S3Boto3Storage warning
AWS_DEFAULT_ACL = None

STORAGES = {
    "default": {
        "BACKEND": "storages.backends.s3boto3.S3Boto3Storage"
    },
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    }
}

# Absolute path to the directory static files should be collected to.
STATIC_ROOT = ""

# URL prefix for static files.
STATIC_URL = "https://www.bordercore.com/static/"

# Additional locations of static files
STATICFILES_DIRS = (
    str(PROJECT_DIR / "static"),
)

# List of finder classes that know how to find static files in
# various locations.
STATICFILES_FINDERS = (
    "django.contrib.staticfiles.finders.FileSystemFinder",
    "django.contrib.staticfiles.finders.AppDirectoriesFinder"
)

# Absolute filesystem path to the directory that will hold user-uploaded files.
MEDIA_ROOT = "blobs"

MUSIC_DIR = "/home/media/music"

# URLs that handle the media served from AWS. Make sure to use a trailing slash.
MEDIA_URL = f"https://{AWS_STORAGE_BUCKET_NAME}.s3.amazonaws.com/"
COVER_URL = "https://blobs.bordercore.com/"
MEDIA_URL_MUSIC = f"https://{AWS_BUCKET_NAME_MUSIC}.s3.amazonaws.com/"
IMAGES_URL = "https://images.bordercore.com/"

ROOT_URLCONF = "config.urls"

# Python dotted path to the WSGI application used by Django's runserver.
WSGI_APPLICATION = "config.wsgi.application"

ASGI_APPLICATION = "config.asgi.application"

CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {"hosts": [("127.0.0.1", 6379)]},
    },
}

ALLOWED_HOSTS = ("localhost", "127.0.0.1", "www.bordercore.com", "bordercore.com", "10.3.2.3", "10.3.2.60", "10.0.0.81", "10.0.0.2")

INSTALLED_APPS = (

    "daphne",
    "channels",

    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.sites",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.admin",
    "django.contrib.admindocs",

    "accounts",
    "blob",
    "book",
    "collection",
    "drill",
    "lumen",
    "feed",
    "fitness",
    "habit",
    "quantified_self",
    "lib",
    "node",
    "tag",
    "bookmark",
    "metrics",
    "music",
    "pygments",
    "quote",
    "reminder",
    "rest_framework",
    "rest_framework.authtoken",
    "search",
    "storages",
    "todo",
    "visualize",

)

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "accounts.middleware.ActiveSessionMiddleware",
]

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
        "rest_framework.authentication.TokenAuthentication"
    ],
    "DEFAULT_FILTER_BACKENDS": ["rest_framework.filters.OrderingFilter"],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.LimitOffsetPagination",
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated"
    ],
    "PAGE_SIZE": 50
}

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [str(PROJECT_DIR / "templates")],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.contrib.auth.context_processors.auth",
                "django.template.context_processors.debug",
                "django.template.context_processors.i18n",
                "django.template.context_processors.media",
                "django.template.context_processors.request",
                "django.template.context_processors.static",
                "django.template.context_processors.tz",
                "django.contrib.messages.context_processors.messages",
                "context_processors.get_counts",
                "context_processors.set_constants",
                "context_processors.get_recent_objects",
                "context_processors.get_recent_searches",
                "context_processors.get_overdue_tasks",
                "context_processors.json_messages"
            ]
        },
    },
]

TEST_RUNNER = "django.test.runner.DiscoverRunner"

LOGIN_URL = "/accounts/login/"

# Elasticsearch config
ELASTICSEARCH_ENDPOINT = os.environ.get("ELASTICSEARCH_ENDPOINT", "http://localhost:9200")
ELASTICSEARCH_INDEX = os.environ.get("ELASTICSEARCH_INDEX", "bordercore")

# OpenAI config
OPENAI_GPT_MODEL = os.environ.get("OPENAI_GPT_MODEL", "gpt-5.6-luna")
OPENAI_REASONING_EFFORT = os.environ.get("OPENAI_REASONING_EFFORT", "low")

ELASTICSEARCH_EXTRA_FIELDS = {}

DJANGO_LOG_DIR = os.environ.get("DJANGO_LOG_DIR", "/var/log/django")

# Ensure the log directory exists; fall back to a local logs/ dir if
# the configured path cannot be created (e.g. /var/log/django on macOS).
try:
    os.makedirs(DJANGO_LOG_DIR, exist_ok=True)
except OSError:
    DJANGO_LOG_DIR = os.path.join(BASE_DIR, "logs")
    os.makedirs(DJANGO_LOG_DIR, exist_ok=True)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "require_debug_false": {
            "()": "django.utils.log.RequireDebugFalse"
        }
    },
    "formatters": {
        "standard": {
            "format": "[%(asctime)s] %(levelname)s [%(name)s:%(lineno)s] %(message)s",
            "datefmt": "%d/%b/%Y %H:%M:%S"
        }
    },
    "handlers": {
        "mail_admins": {
            "level": "ERROR",
            "filters": ["require_debug_false"],
            "class": "django.utils.log.AdminEmailHandler"
        },
        "file": {
            "level": "ERROR",
            "class": "logging.FileHandler",
            "filename": f"{DJANGO_LOG_DIR}/error.log",
        }
    },
    "loggers": {
        "django.request": {
            "handlers": ["file"],
            "level": "ERROR",
            "propagate": False,
        },
        "bordercore": {
            "handlers": ["bordercore"],
            "level": "INFO",
            "propagate": True,
        },
        "bordercore.lib.templatetags.vite_tags": {
            "handlers": ["bordercore", "file"],
            "level": "ERROR",
            "propagate": False,
        }
    }
}

# --- Sentry ---
import sentry_sdk
from redis.exceptions import ConnectionError as RedisConnectionError
from sentry_sdk.types import Event, Hint

SENTRY_DSN = os.environ.get("SENTRY_DSN", "")


def filter_channel_layer_redis_errors(event: Event, hint: Hint) -> Event | None:
    """Drop Daphne's channel layer errors from transient Redis restarts.

    The daily unattended-upgrades run restarts redis-server whenever a security
    update touches openssl, closing port 6379 for about a second. Every open
    websocket consumer logs a burst of failed reconnects during that window,
    then recovers on its own once Redis is listening again. The bursts are
    self-healing and not actionable, so they are not worth reporting.
    """
    if event.get("logger") != "daphne.server":
        return event

    exc_info = hint.get("exc_info")
    if not exc_info:
        return event

    # Walk the chain, since the Redis error may be wrapped or wrapping the
    # underlying socket error.
    exc: BaseException | None = exc_info[1]
    seen: set[int] = set()
    while exc is not None and id(exc) not in seen:
        if isinstance(exc, RedisConnectionError):
            return None
        seen.add(id(exc))
        exc = exc.__cause__ or exc.__context__

    return event


if SENTRY_DSN:
    sentry_sdk.init(
        dsn=SENTRY_DSN,
        traces_sample_rate=float(os.environ.get("SENTRY_TRACES_SAMPLE_RATE", "0.2")),
        send_default_pii=True,
        release=os.environ.get("SENTRY_RELEASE"),
        environment=os.environ.get("SENTRY_ENVIRONMENT", "production"),
        before_send=filter_channel_layer_redis_errors,
    )

# Lumen generation is opt-in; the library remains readable when disabled.
LUMEN_GENERATION_ENABLED = os.environ.get("LUMEN_GENERATION_ENABLED", "false").lower() == "true"
# Jobs are tagged with this value and only claimed by a worker that shares it.
LUMEN_ENVIRONMENT = "production"
LUMEN_QUEUE_LIMIT = 4
LUMEN_JOB_TIMEOUT_SECONDS = 900
