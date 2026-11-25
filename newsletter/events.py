import hashlib
import logging
from datetime import datetime, timedelta, timezone as dt_tz

import httpx
from django.utils import timezone

from . import postmark
from .models import Delivery, Event

logger = logging.getLogger(__name__)

TYPES = {"Delivered": "delivered", "Opened": "open", "LinkClicked": "click", "Bounced": "bounce"}


def fetch_events(now=None):
    """Store new Postmark events for deliveries sent in the last 30 days; return count created."""
    now = now or timezone.now()
    deliveries = Delivery.objects.filter(status="sent", sent_at__gte=now - timedelta(days=30)).exclude(postmark_id="")
    created = 0
    for d in deliveries:
        try:
            raw = postmark.message_events(d.postmark_id)
        except httpx.HTTPError:
            logger.warning("could not fetch events for delivery %s", d.pk)
            continue
        for ev in raw:
            kind = TYPES.get(ev["Type"])
            if not kind:
                continue
            url = ev.get("Details", {}).get("Link", "") if kind == "click" else ""
            try:
                when = datetime.fromisoformat(ev["ReceivedAt"])
            except (KeyError, TypeError, ValueError):
                logger.warning("skipping event with bad ReceivedAt for delivery %s", d.pk)
                continue
            if when.tzinfo is None:
                when = when.replace(tzinfo=dt_tz.utc)
            # hashed: the URL can exceed the column's max_length
            key = hashlib.sha256(f"{d.postmark_id}:{ev['Type']}:{ev['ReceivedAt']}:{url}".encode()).hexdigest()
            _, new = Event.objects.get_or_create(
                postmark_key=key, defaults={"delivery": d, "type": kind, "url": url, "occurred_at": when})
            created += new
    return created
