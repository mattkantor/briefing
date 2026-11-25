import os

os.environ.setdefault("DJANGO_SECRET_KEY", "test")

from .settings import *  # noqa: E402,F401,F403
