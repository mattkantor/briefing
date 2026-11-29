import logging

from html import escape

from django.conf import settings
from django.utils import timezone

from . import emailhtml, notion, postmark
from .models import Article, Delivery, Edition

logger = logging.getLogger(__name__)


GREETING = "{first_name}"  # the drafted letter opens "Hi {first_name},"; filled in per reader at send


def briefing_model(edition, recipient_name, subject=None):
    """The Briefing template's TemplateModel for one recipient."""
    # ponytail: first word of the name; an email address (no name on file) gets "there"
    first = recipient_name.split()[0] if recipient_name.strip() and "@" not in recipient_name else "there"
    return {
        "subject": subject or edition.subject,
        "preview_text": edition.preview_text,
        "edition": f"{timezone.localtime(edition.send_at):%B %Y}".upper(),
        "recipient_name": recipient_name,
        "company_name": edition.client.name,
        "logo_url": settings.BRIEFING_LOGO_URL,
        "linkedin_url": settings.BRIEFING_LINKEDIN_URL,
        "booking_url": settings.BRIEFING_BOOKING_URL,
        "mailing_address": settings.BRIEFING_MAILING_ADDRESS,
        # transactional stream has no {{{pm:unsubscribe}}}; a reply is the opt-out
        "unsubscribe_url": f"mailto:{settings.FROM_EMAIL}?subject=Unsubscribe",
        "briefing_html": edition.html.replace(GREETING, escape(first)),
        "briefing_text": edition.text.replace(GREETING, first),
    }


def preview_copy(edition):
    """An unsaved copy with html/text rendered from the current letter (tests and preview, never the send snapshot)."""
    return Edition(pk=edition.pk, client=edition.client, send_at=edition.send_at, subject=edition.subject,
                   preview_text=edition.preview_text, html=emailhtml.to_email(edition.body), text=emailhtml.to_text(edition.body))


def send_test(edition):
    """Send the current letter only to TEST_TO and record the test. Returns the Postmark id.

    Raises ValueError with a reason Matt can act on."""
    if not settings.TEST_TO:
        raise ValueError("TEST_TO is not set")
    e = Edition.objects.get(pk=edition.pk)
    copy = preview_copy(e)
    if not copy.text.strip() or not e.subject.strip():
        raise ValueError(f"no letter or no Subject yet (status: {e.status}); test a drafted one")
    recipient = e.client.recipient_set.filter(active=True).order_by("id").first()
    name = (recipient.name.strip() or recipient.email) if recipient else "Test Reader"
    try:
        mid = postmark.send_email(settings.TEST_TO, briefing_model(copy, name, "[TEST] " + e.subject))
    except postmark.PostmarkRejected as ex:
        raise ValueError(f"Postmark refused it: {ex}")
    Edition.objects.filter(pk=e.pk).update(
        test_sent_at=timezone.now(), test_ok_at=None, test_hash=emailhtml.fingerprint(e.body, e.subject, e.preview_text))
    return mid


def send_blocked():
    """Why no email may go out right now, or "" if sending is allowed."""
    if not settings.SEND_ENABLED:
        return "SEND_ENABLED is off"
    if not (settings.POSTMARK_SERVER_TOKEN and settings.FROM_EMAIL):
        return "POSTMARK_SERVER_TOKEN or FROM_EMAIL is empty"
    return ""


def _mark_shared(edition):
    """The articles the sent letter links to are now covered: Shared in Notion, so no letter repeats them."""
    arts = Article.objects.filter(client=edition.client, missing_in_notion=False, link__in=emailhtml.links(edition.html))
    edition.articles.set(arts)
    for a in arts.exclude(notion_status="Shared"):
        try:
            notion.update_page(a.notion_page_id, {"Status": notion.select_prop("Shared")})
            Article.objects.filter(pk=a.pk).update(notion_status="Shared")
        except Exception:
            # ponytail: logged, not retried; the next draft's do-not-repeat list misses it until Matt fixes it in Notion
            logger.exception("could not mark article %s Shared", a.pk)


def _not_sent(edition, why):
    logger.warning("edition %s not sent: %s", edition.pk, why)
    Edition.objects.filter(pk=edition.pk, status="sending").update(
        status="awaiting_approval", approved_at=None, send_error=why)


def send_due(now=None):
    """Send every approved, due edition. Returns how many were sent (sent or partial)."""
    now = now or timezone.now()
    if settings.SEND_ENABLED and send_blocked():
        logger.error("%s; sending nothing", send_blocked())
        return 0
    count = 0
    for e in Edition.objects.filter(status="awaiting_approval", approved_at__isnull=False, send_at__lte=now):
        if not settings.SEND_ENABLED:
            logger.info("SEND_ENABLED off: edition %s is approved and due, not sending", e.pk)
            continue
        if Edition.objects.filter(pk=e.pk, status="awaiting_approval", approved_at__isnull=False).update(status="sending") != 1:
            continue  # another run has it, or Matt unapproved it meanwhile
        e.refresh_from_db()
        html, text = emailhtml.to_email(e.body), emailhtml.to_text(e.body)
        if not e.subject.strip():
            _not_sent(e, "Subject is empty")
            continue
        if not text.strip():
            _not_sent(e, "The letter is empty")
            continue
        if not e.client.recipient_set.filter(active=True).exists():
            _not_sent(e, "No active recipients")
            continue
        e.html, e.text, e.send_error = html, text, ""
        e.save(update_fields=["html", "text", "send_error"])  # the snapshot: only this is ever sent
        _mark_shared(e)
        deliver(e)
        count += 1
    return count


def _send(d):
    """One attempt for one Delivery. Returns True if sent."""
    e = d.edition
    try:
        r = d.recipient
        d.postmark_id = postmark.send_email(r.email, briefing_model(e, r.name.strip() or r.email))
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
    edition.send_error = f"{n} deliveries failed" if n else ""
    if edition.sent_at is None:  # a retry keeps the original send time
        edition.sent_at = timezone.now()
    edition.save(update_fields=["status", "sent_at", "send_error"])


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
