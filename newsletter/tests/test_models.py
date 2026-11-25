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
    assert next_send_at(c, datetime(2026, 12, 1, 9, tzinfo=TZ)) == datetime(2026, 12, 8, 9, tzinfo=TZ)


def test_recipient_with_deliveries_cannot_be_deleted(client_):
    from django.db.models import ProtectedError
    _, _, r = _delivery(client_)
    with pytest.raises(ProtectedError):
        r.delete()
