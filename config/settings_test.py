import os

os.environ.setdefault("DJANGO_SECRET_KEY", "test")
os.environ["SENTRY_DSN"] = ""  # tests never report to Sentry, whatever .env says

from .settings import *  # noqa: E402,F401,F403
