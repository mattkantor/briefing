import os

os.environ.setdefault("DJANGO_SECRET_KEY", "test")
os.environ["SENTRY_DSN"] = ""  # tests never report to Sentry, whatever .env says

from .settings import *  # noqa: E402,F401,F403

from huey import MemoryHuey  # noqa: E402

HUEY = MemoryHuey("test")  # never share locks or queued tasks with a running worker's data/huey.db
