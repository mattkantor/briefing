def test_send_disabled_by_default(settings):
    assert settings.SEND_ENABLED is False

def test_timezone():
    from django.conf import settings
    assert settings.TIME_ZONE == "America/Toronto" and settings.USE_TZ
