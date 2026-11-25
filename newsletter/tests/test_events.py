from datetime import timedelta
from unittest.mock import patch

import httpx
import pytest
from django.utils import timezone

from newsletter import events
from newsletter.models import Client, Delivery, Edition, Event, Recipient

pytestmark = pytest.mark.django_db

PAYLOAD = [
    {"Type": "Delivered", "ReceivedAt": "2026-11-25T10:00:00.123-05:00", "Details": {}},
    {"Type": "Opened", "ReceivedAt": "2026-11-25T11:00:00Z", "Details": {}},
    {"Type": "LinkClicked", "ReceivedAt": "2026-11-25T12:00:00", "Details": {"Link": "https://e.com/a"}},
    {"Type": "Bounced", "ReceivedAt": "2026-11-20T10:00:00.8330000-05:00", "Details": {}},
]


def make(email, sent_ago, pm="m1"):
    c = Client.objects.get_or_create(name="C")[0]
    ed = Edition.objects.get_or_create(client=c, notion_page_id="p1", defaults={"send_at": timezone.now()})[0]
    r = Recipient.objects.create(client=c, email=email)
    return Delivery.objects.create(edition=ed, recipient=r, status="sent", postmark_id=pm,
                                   sent_at=timezone.now() - sent_ago)


def test_events_stored_once():
    make("a@x.com", timedelta(days=1))
    with patch("newsletter.postmark.message_events", return_value=PAYLOAD):
        assert events.fetch_events() == 4
        assert events.fetch_events() == 0
    assert Event.objects.count() == 4
    click = Event.objects.get(type="click")
    assert click.url == "https://e.com/a" and click.occurred_at.tzinfo is not None


def test_old_deliveries_skipped():
    make("a@x.com", timedelta(days=31))
    with patch("newsletter.postmark.message_events") as me:
        assert events.fetch_events() == 0
    me.assert_not_called()


def test_unknown_type_ignored():
    make("a@x.com", timedelta(days=1))
    with patch("newsletter.postmark.message_events",
               return_value=[{"Type": "Transient", "ReceivedAt": "2026-11-25T10:00:00Z", "Details": {}}]):
        assert events.fetch_events() == 0


def test_one_failure_does_not_stop_others():
    make("a@x.com", timedelta(days=1), "bad")
    make("b@x.com", timedelta(days=1), "ok")

    def fake(mid):
        if mid == "bad":
            raise httpx.ConnectError("x")
        return PAYLOAD

    with patch("newsletter.postmark.message_events", side_effect=fake):
        assert events.fetch_events() == 4


def test_long_urls_and_bad_timestamps():
    make("a@x.com", timedelta(days=1))
    base = "https://e.com/" + "a" * 500
    evs = [{"Type": "LinkClicked", "ReceivedAt": "2026-11-25T12:00:00Z", "Details": {"Link": base + t}}
           for t in ("x", "y")]
    evs += [{"Type": "Opened", "Details": {}}, {"Type": "Opened", "ReceivedAt": "junk", "Details": {}}]
    with patch("newsletter.postmark.message_events", return_value=evs):
        assert events.fetch_events() == 2
