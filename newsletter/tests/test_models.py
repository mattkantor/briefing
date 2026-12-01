from datetime import datetime, time
from zoneinfo import ZoneInfo

import pytest
from django.db import IntegrityError, transaction

from newsletter.models import (Client, Delivery, Edition, Event, Recipient,
                               next_send_at)

TZ = ZoneInfo("America/Toronto")


@pytest.fixture
def client_(db):
    return Client.objects.create(name="A", notion_page_id="p1", send_weekday=1, send_time=time(9))


def test_recipient_unique_per_client(client_):
    Recipient.objects.create(client=client_, name="x", email="a@b.co")
    with pytest.raises(IntegrityError), transaction.atomic():
        Recipient.objects.create(client=client_, name="y", email="a@b.co")
    other = Client.objects.create(name="B", notion_page_id="p2")
    Recipient.objects.create(client=other, name="x", email="a@b.co")


def _delivery(client_):
    ed = Edition.objects.create(client=client_, send_at=datetime(2026, 12, 1, 9, tzinfo=TZ))
    r = Recipient.objects.create(client=client_, name="x", email="a@b.co")
    return Delivery.objects.create(edition=ed, recipient=r), ed, r


def test_delivery_unique(client_):
    _, ed, r = _delivery(client_)
    with pytest.raises(IntegrityError), transaction.atomic():
        Delivery.objects.create(edition=ed, recipient=r)


def test_event_postmark_key_unique(client_):
    d, _, _ = _delivery(client_)
    Event.objects.create(delivery=d, type="open", occurred_at=datetime(2026, 12, 1, tzinfo=TZ), postmark_key="k")
    with pytest.raises(IntegrityError), transaction.atomic():
        Event.objects.create(delivery=d, type="open", occurred_at=datetime(2026, 12, 1, tzinfo=TZ), postmark_key="k")


def test_next_send_at():
    c = Client(send_weekday=1, send_time=time(9))
    assert next_send_at(c, datetime(2026, 11, 27, 8, tzinfo=TZ)) == datetime(2026, 12, 1, 9, tzinfo=TZ)
    # strictly after: at Dec 1 09:00 the next is Jan's first Tuesday (year rollover)
    assert next_send_at(c, datetime(2026, 12, 1, 9, tzinfo=TZ)) == datetime(2027, 1, 5, 9, tzinfo=TZ)
    # month starting on a Tuesday: Sep 1 2026 is one
    assert next_send_at(c, datetime(2026, 8, 5, tzinfo=TZ)) == datetime(2026, 9, 1, 9, tzinfo=TZ)
    # across the Mar 14 2027 DST switch: still 09:00 local
    assert next_send_at(c, datetime(2027, 3, 3, tzinfo=TZ)) == datetime(2027, 4, 6, 9, tzinfo=TZ)


def test_recipient_with_deliveries_cannot_be_deleted(client_):
    from django.db.models import ProtectedError
    _, _, r = _delivery(client_)
    with pytest.raises(ProtectedError):
        r.delete()


def test_impact_parts():
    from newsletter.models import Article
    a = Article(impact="Value: high — cuts cost\nImpact: Saves money.\nAction: None.\n(From the summary only; the article didn't open.)")
    assert a.impact_parts == {"value": "high — cuts cost", "level": "High", "reason": "cuts cost",
                              "impact": "Saves money.", "note": "(From the summary only; the article didn't open.)"}
    assert Article(impact="free text").impact_parts == {}
    for raw in ("Low. Vendor pitch.", "Low – vendor pitch", "Low - vendor pitch", "Low: vendor pitch"):
        a = Article(impact=f"Value: {raw}\nImpact: x")
        assert (a.impact_level, a.impact_parts["reason"].lower()) == ("low", "vendor pitch"), raw
