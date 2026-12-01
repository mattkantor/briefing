import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv
from huey import SqliteHuey

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

DEBUG = os.environ.get("DEBUG", "").lower() == "true"

import sys

# Sentry only where the app does real work: gunicorn (not manage.py), the dev server, the worker,
# and the pipeline commands. Housekeeping (migrate, shell, check, ...) stays off it.
SENTRY_COMMANDS = {"runserver", "run_huey", "collect", "draft", "send_test"}
_command = sys.argv[1] if sys.argv[0].endswith("manage.py") and len(sys.argv) > 1 else None

if os.environ.get("SENTRY_DSN") and (_command is None or _command in SENTRY_COMMANDS):
    import logging

    import sentry_sdk
    from sentry_sdk.integrations.huey import HueyIntegration
    from sentry_sdk.integrations.logging import LoggingIntegration

    sentry_sdk.init(
        dsn=os.environ["SENTRY_DSN"],
        environment="development" if DEBUG else "production",
        traces_sample_rate=1.0 if DEBUG else 0.1,
        integrations=[
            # logger.exception(...) is how tasks report failures they survive; make those issues too
            LoggingIntegration(event_level=logging.ERROR),
            # ponytail: no cron monitor while this runs on a laptop (every sleep would alert as a missed run).
            # On a server: HueyIntegration(monitor_periodic_tasks=True,
            #     exclude_periodic_tasks=[r".*(collect|draft|sync|events|backup)_task$"])  # free plan: 1 monitor
            HueyIntegration(),
        ],
    )
# ponytail: insecure key only under DEBUG; anything else must set DJANGO_SECRET_KEY.
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or ("dev-insecure" if DEBUG else None)
if not SECRET_KEY:
    raise ImproperlyConfigured("Set DJANGO_SECRET_KEY (or DEBUG=true for local dev)")
ALLOWED_HOSTS = [
    h.strip() for h in (os.environ.get("ALLOWED_HOSTS") or "localhost,127.0.0.1").split(",") if h.strip()
]

DATA_DIR = Path(os.environ.get("DATA_DIR") or PROJECT_ROOT / "data")
DATA_DIR.mkdir(parents=True, exist_ok=True)

SEND_ENABLED = os.environ.get("SEND_ENABLED", "").lower() == "true"
TEST_TO = os.environ.get("TEST_TO", "")
FROM_EMAIL = os.environ.get("FROM_EMAIL", "")
FROM_NAME = os.environ.get("FROM_NAME") or "Matt Kantor"
NOTION_TOKEN = os.environ.get("NOTION_TOKEN", "")
# new clients get their page under this one
NOTION_NEWSBOT_PAGE = os.environ.get("NOTION_NEWSBOT_PAGE", "41ec10dcabba809084b8e30f7e6d4dde")
POSTMARK_SERVER_TOKEN = os.environ.get("POSTMARK_SERVER_TOKEN", "")
POSTMARK_TEMPLATE = os.environ.get("POSTMARK_TEMPLATE") or "next-version-briefing"  # Postmark template alias
# same in every letter; filled into the template's header and footer
BRIEFING_LOGO_URL = os.environ.get("BRIEFING_LOGO_URL", "")
BRIEFING_LINKEDIN_URL = os.environ.get("BRIEFING_LINKEDIN_URL", "")
BRIEFING_BOOKING_URL = os.environ.get("BRIEFING_BOOKING_URL", "")
BRIEFING_MAILING_ADDRESS = os.environ.get("BRIEFING_MAILING_ADDRESS", "")

HARNESS_TIMEOUT = 3600
# Tool names: "API-" + operationId from the OpenAPI spec bundled in @notionhq/notion-mcp-server@2.6.1
# (scripts/notion-openapi.json). 2.x queries data sources, not databases.
HARNESS_ALLOWED_TOOLS = [
    *(
        f"mcp__notion__API-{t}"
        for t in (
            "post-search",
            "retrieve-a-page",
            "retrieve-a-database",
            "retrieve-a-data-source",
            "query-data-source",
            "get-block-children",
            "patch-block-children",
            "patch-page",
            "post-page",
        )
    ),
    # cwd is PROJECT_ROOT; Read only what the skills need, never .env
    "Read(./.claude/**)",
    "Read(./voice/**)",
    "Read(./notion-schema.md)",
    "Read(./prompts/**)",
    "Edit(./data/tmp/**)",
    "Bash(wc -w:*)",
    "Glob",
    "WebFetch",
    "Bash(python3 .claude/skills/newsletter-collect/perplexity_search.py:*)",
]
HARNESS_DISALLOWED_TOOLS = ["Read(./.env)", "Read(**/.env)"]

INSTALLED_APPS = [
    "unfold",  # admin theme; must come before django.contrib.admin
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "huey.contrib.djhuey",
    "newsletter",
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
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [PROJECT_ROOT / "templates"],  # templates/admin/index.html: the dashboard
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

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": DATA_DIR / "db.sqlite3",
        # wait out writer locks under 4 worker threads; WAL lets readers run while one writes
        # (backup.sh uses sqlite3 .backup, which copies the -wal file's contents too)
        "OPTIONS": {"timeout": 20, "transaction_mode": "IMMEDIATE",
                    "init_command": "PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;"},
    }
}
UNFOLD = {
    "SITE_TITLE": "Newsletter",
    "SITE_HEADER": "Newsletter",
    # Tailwind blue (accent) on slate (grays)
    "COLORS": {
        "primary": {
            "50": "oklch(97% .014 254.604)",
            "100": "oklch(93.2% .032 255.585)",
            "200": "oklch(88.2% .059 254.128)",
            "300": "oklch(80.9% .105 251.813)",
            "400": "oklch(70.7% .165 254.624)",
            "500": "oklch(62.3% .214 259.815)",
            "600": "oklch(54.6% .245 262.881)",
            "700": "oklch(48.8% .243 264.376)",
            "800": "oklch(42.4% .199 265.638)",
            "900": "oklch(37.9% .146 265.522)",
            "950": "oklch(28.2% .091 267.935)",
        },
        "base": {
            "50": "oklch(98.4% .003 247.858)",
            "100": "oklch(96.8% .007 247.896)",
            "200": "oklch(92.9% .013 255.508)",
            "300": "oklch(86.9% .022 252.894)",
            "400": "oklch(70.4% .04 256.788)",
            "500": "oklch(55.4% .046 257.417)",
            "600": "oklch(44.6% .043 257.281)",
            "700": "oklch(37.2% .044 257.287)",
            "800": "oklch(27.9% .041 260.031)",
            "900": "oklch(20.8% .042 265.755)",
            "950": "oklch(12.9% .042 264.695)",
        },
    },
}

LOGIN_URL = "app:login"
PASSWORD_RESET_TIMEOUT = 15 * 60  # emailed sign-in links (they use the password-reset token) last 15 minutes

HUEY = SqliteHuey(filename=str(DATA_DIR / "huey.db"))

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": f"django.contrib.auth.password_validation.{n}"}
    for n in (
        "UserAttributeSimilarityValidator",
        "MinimumLengthValidator",
        "CommonPasswordValidator",
        "NumericPasswordValidator",
    )
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "America/Toronto"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = PROJECT_ROOT / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

if not DEBUG:
    # Caddy terminates TLS and forwards X-Forwarded-Proto.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    CSRF_TRUSTED_ORIGINS = [f"https://{h}" for h in ALLOWED_HOSTS]
