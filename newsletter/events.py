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
            when = datetime.fromisoformat(ev["ReceivedAt"])
            if when.tzinfo is None:
                when = when.replace(tzinfo=dt_tz.utc)
            key = f"{d.postmark_id}:{ev['Type']}:{ev['ReceivedAt']}:{url}"
            _, new = Event.objects.get_or_create(
                postmark_key=key, defaults={"delivery": d, "type": kind, "url": url, "occurred_at": when})
            created += new
    return created
