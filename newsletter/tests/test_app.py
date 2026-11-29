from datetime import timedelta

import pytest
from django.contrib.auth.models import User
from django.utils import timezone

from newsletter.models import Client, Delivery, Edition, Event, Recipient, Run, next_send_at

pytestmark = pytest.mark.django_db


@pytest.fixture
def c():
    return Client.objects.create(name="Acme", notion_option="Acme")


@pytest.fixture
def web(client, c):
    client.force_login(User.objects.create_superuser("m", "m@x.co", "pw"))
    return client


def month_of(dt):
    return f"{timezone.localtime(dt):%Y-%m}"


def test_anonymous_redirected_to_login(client, c):
    for url in ("/", "/activity/", f"/clients/{c.pk}/settings/"):
        r = client.get(url)
        assert r.status_code == 302 and "login" in r.url


def test_home_redirects_to_month_and_client(web, c):
    Client.objects.create(name="Zed")
    r = web.get("/")
    send = next_send_at(c, timezone.now())
    assert r.status_code == 302 and r.url == f"/{month_of(send)}/{c.pk}/"


def test_pages_render(web, c):
    e = Edition.objects.create(client=c, send_at=timezone.now() - timedelta(days=3), status="sent",
                               sent_at=timezone.now(), subject="Old one", body="<p>Sent letter</p>", html="<p>Sent letter</p>")
    Run.objects.create(kind="collect", finished=timezone.now(), exit_code=0, output="collected 4")
    for url in (f"/clients/{c.pk}/settings/", f"/clients/{c.pk}/recipients/", f"/clients/{c.pk}/past/",
                f"/editions/{e.pk}/", "/activity/", "/clients/new/"):
        r = web.get(url)
        assert r.status_code == 200, url
        assert "Acme" in r.content.decode(), url  # the sidebar lists the client everywhere
    assert "collected 4" in web.get("/activity/").content.decode()


def test_sidebar_shows_next_step(web, c):
    send = next_send_at(c, timezone.now())
    Edition.objects.create(client=c, send_at=send, status="planning")
    body = web.get(f"/clients/{c.pk}/settings/?month={month_of(send)}").content.decode()
    assert "Articles picked" in body  # nothing Reviewed yet: that's the next step


def test_add_and_edit_recipient(web, c):
    r = web.post(f"/clients/{c.pk}/recipients/", {"name": "Jane", "email": "jane@x.co", "reader_notes": "", "active": "on"})
    assert r.status_code == 302 and Recipient.objects.filter(client=c, email="jane@x.co").exists()
    r = web.post(f"/clients/{c.pk}/recipients/", {"name": "Dup", "email": "jane@x.co", "active": "on"})
    assert r.status_code == 200 and "already" in r.content.decode()
    assert Recipient.objects.filter(client=c).count() == 1
    rec = Recipient.objects.get(email="jane@x.co")
    r = web.post(f"/recipients/{rec.pk}/", {"name": "Jane D", "email": "jane@x.co", "reader_notes": "likes margins"})
    rec.refresh_from_db()
    assert r.status_code == 200 and rec.name == "Jane D" and rec.reader_notes == "likes margins" and not rec.active


def test_client_settings_and_new(web, c):
    r = web.post(f"/clients/{c.pk}/settings/", {"name": "Acme Co", "send_weekday": 1, "send_time": "09:00",
                                                "notion_page_id": "", "articles_db_id": "db", "notion_option": "Acme", "active": "on"})
    c.refresh_from_db()
    assert r.status_code == 302 and c.name == "Acme Co" and c.articles_db_id == "db"
    r = web.post("/clients/new/", {"name": "Beta", "send_weekday": 1, "send_time": "09:00", "active": "on"})
    assert r.status_code == 302 and Client.objects.filter(name="Beta").exists()


def test_past_counts(web, c):
    a = Recipient.objects.create(client=c, email="a@x.co")
    b = Recipient.objects.create(client=c, email="b@x.co")
    e = Edition.objects.create(client=c, send_at=timezone.now() - timedelta(days=3), status="partial",
                               sent_at=timezone.now(), subject="Nov letter", html="<p>x</p>", body="<p>x</p>")
    da = Delivery.objects.create(edition=e, recipient=a, status="sent")
    Delivery.objects.create(edition=e, recipient=b, status="failed")
    Event.objects.create(delivery=da, type="open", occurred_at=timezone.now(), postmark_key="k1")
    Event.objects.create(delivery=da, type="click", url="https://x", occurred_at=timezone.now(), postmark_key="k2")
    body = web.get(f"/clients/{c.pk}/past/").content.decode()
    assert "Nov letter" in body
    page = web.get(f"/editions/{e.pk}/").content.decode()
    assert "a@x.co" in page and "b@x.co" in page and "<p>x</p>" in page
