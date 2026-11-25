import logging

from django.conf import settings
from django.utils import timezone

from . import notion, postmark, render
from .models import Delivery, Edition

logger = logging.getLogger(__name__)


def _notion(edition, props):
    try:
        notion.update_page(edition.notion_page_id, props)
    except Exception:
        logger.exception("could not update Notion row for edition %s", edition.pk)


def send_blocked():
    """Why no email may go out right now, or "" if sending is allowed."""
    if not settings.SEND_ENABLED:
        return "SEND_ENABLED is off"
    if not (settings.POSTMARK_SERVER_TOKEN and settings.FROM_EMAIL):
        return "POSTMARK_SERVER_TOKEN or FROM_EMAIL is empty"
    return ""


def send_due(now=None):
    """Send every approved, due edition. Returns how many were sent (sent or partial)."""
    now = now or timezone.now()
    if settings.SEND_ENABLED and send_blocked():
        logger.error("%s; sending nothing", send_blocked())
        return 0
    count = 0
    due = Edition.objects.filter(status="awaiting_approval", send_at__lte=now, notion_page_id__isnull=False)
    for e in due:
        try:
            props = notion.get_page(e.notion_page_id)["properties"]
        except Exception:
            logger.exception("could not read Notion row for edition %s", e.pk)
            continue
        if ((props.get("Status") or {}).get("select") or {}).get("name") != "Approved":
            continue
        if not settings.SEND_ENABLED:
            logger.info("SEND_ENABLED off: edition %s is approved and due, not sending", e.pk)
            continue
        if Edition.objects.filter(pk=e.pk, status="awaiting_approval").update(status="sending") != 1:
            continue  # another run has it
        try:
            html, text = render.render(notion.get_blocks(e.notion_page_id))
            subject = notion.plain(props.get("Subject")).strip()
            if not subject:
                raise ValueError("Subject is empty")
            if not e.client.recipient_set.filter(active=True).exists():
                raise ValueError("No active recipients")
        except Exception as ex:
            logger.warning("edition %s not sent: %s", e.pk, ex)
            Edition.objects.filter(pk=e.pk, status="sending").update(status="awaiting_approval")
            _notion(e, {"Status": notion.select_prop("Failed"), "Send error": notion.text_prop(str(ex) or type(ex).__name__)})
            continue
        e.status, e.subject, e.html, e.text = "sending", subject, html, text
        e.save(update_fields=["subject", "html", "text"])  # the snapshot: only this is ever sent
        deliver(e)
        count += 1
    return count


def _send(d):
    """One attempt for one Delivery. Returns True if sent."""
    e = d.edition
    try:
        d.postmark_id = postmark.send_email(d.recipient.email, e.subject, e.html, e.text)
        d.status, d.sent_at, d.error = "sent", timezone.now(), ""
    except postmark.PostmarkRejected as ex:
        d.status, d.error = "failed", str(ex)
    except Exception as ex:
        # timeout, network or anything unknown: it may have gone out, so never retry it
        logger.exception("delivery %s outcome unknown", d.pk)
        d.status, d.error = "pending", f"{type(ex).__name__}: {ex}"
    d.save()
    return d.status == "sent"


def _finish(edition):
    n = edition.delivery_set.exclude(status="sent").count()
    edition.status = "partial" if n else "sent"
    props = {
        "Status": notion.select_prop("Sent"),
        "Send error": notion.text_prop(f"{n} deliveries failed") if n else {"rich_text": []},
    }
    if edition.sent_at is None:  # a retry keeps the original send time
        edition.sent_at = timezone.now()
        props["Sent at"] = notion.date_prop(edition.sent_at)
    edition.save(update_fields=["status", "sent_at"])
    _notion(edition, props)


def deliver(edition):
    for r in edition.client.recipient_set.filter(active=True).exclude(delivery__edition=edition):
        d, created = Delivery.objects.get_or_create(edition=edition, recipient=r)
        if created:
            _send(d)
    _finish(edition)


def retry_failed(edition):
    """Resend failed Deliveries from the snapshot. Pending ones are never retried."""
    blocked = send_blocked()
    if blocked:
        logger.warning("not retrying edition %s: %s", edition.pk, blocked)
        return 0
    edition.refresh_from_db()  # status and snapshot from the row, not a stale object
    if edition.status not in ("sent", "partial"):
        return 0
    failed = list(edition.delivery_set.filter(status="failed", recipient__active=True).select_related("recipient"))
    n = 0
    for d in failed:
        # claim the row: a concurrent retry that already took it is skipped; a crash leaves it pending
        if Delivery.objects.filter(pk=d.pk, status="failed").update(status="pending") != 1:
            continue
        d.status = "pending"
        n += _send(d)
    if failed:
        _finish(edition)
    return n
