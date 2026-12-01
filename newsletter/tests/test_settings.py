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
    assert s.ALLOWED_HOSTS == ["localhost", "127.0.0.1"]
    assert s.FROM_NAME == "Matt Kantor"
    assert s.DEBUG is False and s.SEND_ENABLED is False


def test_missing_secret_key_without_debug_raises(load):
    with pytest.raises(ImproperlyConfigured):
        load()


def test_debug_allows_dev_key(load):
    assert load(DEBUG="true").SECRET_KEY == "dev-insecure"


def test_production_hardening_when_not_debug(load):
    s = load(DJANGO_SECRET_KEY="x", ALLOWED_HOSTS="a.example.com,b.example.com")
    assert s.SECURE_PROXY_SSL_HEADER == ("HTTP_X_FORWARDED_PROTO", "https")
    assert s.SESSION_COOKIE_SECURE and s.CSRF_COOKIE_SECURE
    assert s.CSRF_TRUSTED_ORIGINS == ["https://a.example.com", "https://b.example.com"]


def test_no_hardening_under_debug(load):
    import config.settings as mod
    vars(mod).pop("SESSION_COOKIE_SECURE", None)  # reload keeps stale attrs
    assert not hasattr(load(DEBUG="true"), "SESSION_COOKIE_SECURE")


def test_sqlite_timeout(load):
    assert load(DEBUG="true").DATABASES["default"]["OPTIONS"]["timeout"] == 20


def test_sqlite_wal(load):
    assert "journal_mode=WAL" in load(DEBUG="true").DATABASES["default"]["OPTIONS"]["init_command"]
