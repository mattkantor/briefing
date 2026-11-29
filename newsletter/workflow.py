"""An edition's checklist and the actions on it, for the app.

Steps are worked out from the edition itself, never stored.
"""
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from . import emailhtml, notion
from .models import Article, Client, Edition, next_send_at

WINDOW = timedelta(days=7)
RESETTABLE = ("awaiting_approval", "planning", "draft_failed")
LOCKED = ("drafting", "sending", "sent", "partial")  # the letter can't be edited
UNSENT = ("planning", "drafting", "draft_failed", "awaiting_approval", "sending")


def _linked(e):
    return Article.objects.filter(client=e.client, missing_in_notion=False, link__in=emailhtml.links(e.body))


def working_set(e):
    """This edition's articles: the ones its letter links to, plus the client's current Reviewed picks."""
    return Article.objects.filter(client=e.client, missing_in_notion=False).filter(
        Q(link__in=emailhtml.links(e.body)) | Q(notion_status="Reviewed"))


def save_letter(e, body, subject, preview):
    """Autosave. Raises ValueError when the letter is locked (drafting or sending) or changed status meanwhile."""
    body, subject, preview = emailhtml.clean(body), subject.strip(), preview.strip()
    if e.status in LOCKED:
        raise ValueError(f"the letter is locked while it is {e.get_status_display().lower()}")
    fields = dict(body=body, subject=subject, preview_text=preview)
    if (body, subject, preview) != (e.body, e.subject, e.preview_text):
        fields["approved_at"] = None  # approve exactly what goes out
    if e.status in ("planning", "draft_failed") and emailhtml.to_text(body).strip():
        fields["status"] = "awaiting_approval"  # a hand-written letter counts as drafted
    # by filter on the status we loaded: send_due may have claimed it since
    if not Edition.objects.filter(pk=e.pk, status=e.status).update(**fields):
        raise ValueError("it changed since the page loaded: reload")


def reset(e, article_status):
    """Clear the letter and put the working set back to `article_status` (Reviewed = Redraft, New = Re-pick).

    Raises ValueError if the edition is drafting, sending or sent."""
    assert article_status in ("Reviewed", "New")
    arts = list(working_set(e))
    if not Edition.objects.filter(pk=e.pk, status__in=RESETTABLE).update(status="planning"):
        raise ValueError(f"can't reset: it is {Edition.objects.get(pk=e.pk).get_status_display()}")
    for a in arts:
        if a.notion_status != article_status:
            notion.update_page(a.notion_page_id, {"Status": notion.select_prop(article_status)})
            Article.objects.filter(pk=a.pk).update(notion_status=article_status)
    Edition.objects.filter(pk=e.pk).update(
        body="", subject="", preview_text="", html="", text="", approved_at=None, send_error="",
        test_sent_at=None, test_ok_at=None, test_hash="")


def _fresh(e):
    return bool(e.test_sent_at) and e.test_hash == emailhtml.fingerprint(e.body, e.subject, e.preview_text)


def mark_good(e):
    if not _fresh(e):
        raise ValueError("send a test of the current letter first")
    Edition.objects.filter(pk=e.pk).update(test_ok_at=timezone.now())


def approve(e):
    if e.status != "awaiting_approval":
        raise ValueError("draft the letter first")
    if not e.subject.strip() or not emailhtml.to_text(e.body).strip():
        raise ValueError("the subject or the letter is empty")
    if not Edition.objects.filter(pk=e.pk, status="awaiting_approval").update(approved_at=timezone.now(), send_error=""):
        raise ValueError("it changed since the page loaded: reload")


def unapprove(e):
    Edition.objects.filter(pk=e.pk, status="awaiting_approval").update(approved_at=None)


def _month(dt):
    return timezone.localtime(dt).date().replace(day=1)


def months(now=None):
    """Months with editions, plus the month of each active client's next send."""
    now = now or timezone.now()
    ms = {_month(d) for d in Edition.objects.filter(missing_in_notion=False).values_list("send_at", flat=True)}
    ms |= {_month(next_send_at(c, now)) for c in Client.objects.filter(active=True)}
    return sorted(ms)


def issue(client, month):
    """The client's edition for that month (a date on the 1st), newest first; None if there isn't one."""
    eds = [e for e in Edition.objects.filter(client=client, missing_in_notion=False).order_by("-id") if _month(e.send_at) == month]
    return next(iter(eds), None)


def dashboard_edition(client, now):
    """Overdue and unsent first, then sent in the last 7 days, then the earliest upcoming (send_at may be edited)."""
    eds = Edition.objects.filter(client=client, missing_in_notion=False)
    return (eds.filter(send_at__lte=now, status__in=UNSENT).exclude(status="planning").order_by("send_at").first()
            or eds.filter(sent_at__gte=now - WINDOW).order_by("-sent_at").first()
            or eds.filter(send_at__gt=now, status__in=UNSENT).order_by("send_at", "-id").first()
            or eds.filter(status="planning").order_by("-id").first())


def in_window(e, now):
    return e.send_at - now <= WINDOW or e.status in ("sent", "partial")


def _step(key, label, state, detail=""):
    return {"key": key, "label": label, "state": state, "detail": detail}


def steps(e, now=None):
    """The checklist. state: done | todo | optional | failed. The first required todo is marked next."""
    drafted = e.status in ("awaiting_approval", "sending", "sent", "partial")
    reviewed = e.client.article_set.filter(notion_status="Reviewed", missing_in_notion=False).count()
    picked = _linked(e).count() if drafted else reviewed
    recipients = e.client.recipient_set.filter(active=True).count()
    fresh = _fresh(e)
    sent = e.status in ("sending", "sent", "partial")
    out = [
        _step("theme", "Theme", "done" if e.theme.strip() else "optional", "" if e.theme.strip() else "empty: Claude picks"),
        _step("intro", "Intro", "done" if e.intro.strip() else "optional", "" if e.intro.strip() else "empty: Claude writes it"),
        _step("signoff", "Signoff", "done" if e.signoff.strip() else "optional", "" if e.signoff.strip() else "empty: Claude writes it"),
        _step("articles", "Articles picked", "done" if picked else "todo", f"{picked} {'in the letter' if drafted else 'Reviewed'}"),
        _step("recipients", "Recipients", "done" if recipients else "todo", f"{recipients} active"),
        _step("draft", "Drafted",
              "done" if drafted else "failed" if e.status == "draft_failed" else "todo",
              {"drafting": "running now", "draft_failed": e.send_error or "failed: Draft now to retry"}.get(e.status, "")),
        _step("test", "Test sent", "done" if fresh or sent else "todo",
              "edited since the test: send again" if e.test_sent_at and not fresh and not sent else ""),
        _step("test_ok", "Test looks good", "done" if (fresh and e.test_ok_at) or sent else "todo"),
        _step("approved", "Approved", "done" if e.approved_at or sent else "todo"),
    ]
    if e.status in ("sent", "partial"):
        ds = e.delivery_set
        out.append(_step("sent", "Sent", "done" if e.status == "sent" else "failed",
                         f"{ds.filter(status='sent').count()} sent, {ds.exclude(status='sent').count()} not, "
                         f"{ds.filter(event__type='bounce').distinct().count()} bounced"))
    elif e.send_error and drafted:
        out.append(_step("sent", "Sent", "failed", f"not sent: {e.send_error}"))
    else:
        out.append(_step("sent", "Sent", "todo", timezone.localtime(e.send_at).strftime("%a %b %-d, %H:%M")))
    nxt = next((s for s in out if s["state"] in ("todo", "failed")), None)
    if nxt:
        nxt["next"] = True
    return out


def actions(e):
    """Which buttons show. Draft now checks Notion for Reviewed articles when pressed (the mirror lags)."""
    has_reviewed = e.client.article_set.filter(notion_status="Reviewed", missing_in_notion=False).exists()
    drafted = e.status == "awaiting_approval"
    return {
        "draft_now": e.status in ("planning", "draft_failed"),
        "send_test": drafted,
        "mark_good": drafted and _fresh(e) and not e.test_ok_at,
        "approve": drafted and not e.approved_at,
        "unapprove": drafted and bool(e.approved_at),
        "redraft": drafted,
        "repick": e.status in RESETTABLE and (drafted or has_reviewed),
    }


def card(e, now=None):
    """Everything the checklist card template needs, for the dashboard and the Edition page."""
    now = now or timezone.now()
    days = (timezone.localtime(e.send_at).date() - timezone.localdate(now)).days
    return {
        "client": e.client, "edition": e, "steps": steps(e, now), "actions": actions(e),
        "send": timezone.localtime(e.send_at).strftime("%a %b %-d, %H:%M"),
        "when": "sent" if e.status in ("sent", "partial") else
                f"{days} days out" if days > 1 else "tomorrow" if days == 1 else "today" if days == 0 else f"{-days} days overdue",
    }
