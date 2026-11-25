import importlib

import pytest
from django.core.exceptions import ImproperlyConfigured

KEYS = ["SEND_ENABLED", "ALLOWED_HOSTS", "FROM_NAME", "DEBUG", "DJANGO_SECRET_KEY"]


@pytest.fixture
def load(monkeypatch):
    """Reload config.settings under a controlled env (real .env ignored)."""
    import config.settings as mod

    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: None)
    for k in KEYS:
        monkeypatch.delenv(k, raising=False)

    def _load(**env):
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        return importlib.reload(mod)

    yield _load
    monkeypatch.undo()
    importlib.reload(mod)


def test_send_disabled_by_default(load):
    assert load(DJANGO_SECRET_KEY="x").SEND_ENABLED is False


def test_timezone():
    from django.conf import settings
    assert settings.TIME_ZONE == "America/Toronto" and settings.USE_TZ


def test_empty_env_values_use_defaults(load):
    s = load(DJANGO_SECRET_KEY="x", ALLOWED_HOSTS="", FROM_NAME="", DEBUG="", SEND_ENABLED="")
    assert s.ALLOWED_HOSTS == ["localhost"]
    assert s.FROM_NAME == "Matt Kantor"
    assert s.DEBUG is False and s.SEND_ENABLED is False


def test_missing_secret_key_without_debug_raises(load):
    with pytest.raises(ImproperlyConfigured):
        load()


def test_debug_allows_dev_key(load):
    assert load(DEBUG="true").SECRET_KEY == "dev-insecure"
