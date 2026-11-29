"""The per-edition checklist on the dashboard, and the dashboard's buttons.

Steps are worked out from synced state, never stored, so they can't drift from Notion.
"""
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from . import notion
from .models import Article, Edition

WINDOW = timedelta(days=7)
RESETTABLE = ("awaiting_approval", "planning")  # draft_failed: Draft now retries on a fresh page
UNSENT = ("planning", "drafting", "draft_failed", "awaiting_approval", "sending")


def working_set(e):
    """This edition's articles: the ones its letter links to, plus the client's current Reviewed picks."""
    return Article.objects.filter(
        Q(pk__in=e.articles.values("pk")) | Q(client=e.client, notion_status="Reviewed", missing_in_notion=False)
    ).distinct()


def reset(e, article_status):
    """Clear the letter and put the working set back to `article_status` (Reviewed = Redraft, New = Re-pick).

    Raises ValueError if the edition is drafting, sending or sent."""
    assert article_status in ("Reviewed", "New")
    # claim first, like send_due: once it's planning, send_due can't take it even if Notion says Approved
    if not Edition.objects.filter(pk=e.pk, status__in=RESETTABLE).update(status="planning"):
        raise ValueError(f"can't reset: it is {Edition.objects.get(pk=e.pk).get_status_display()}")
    arts = list(working_set(e))
    notion.update_page(e.notion_page_id, {
        "Status": notion.select_prop("Planning"),
        "Subject": {"rich_text": []}, "Preview text": {"rich_text": []}, "Send error": {"rich_text": []},
    })
    for a in arts:
        if a.notion_status != article_status:
            notion.update_page(a.notion_page_id, {"Status": notion.select_prop(article_status)})
            Article.objects.filter(pk=a.pk).update(notion_status=article_status)
    # ponytail: one DELETE per block, ~1s for a letter; move to Huey if Notion rate limits bite
    for b in notion.get_blocks(e.notion_page_id):
        notion.delete_block(b["id"])
    e.articles.clear()
    Edition.objects.filter(pk=e.pk).update(
        notion_status="Planning", subject="", preview_text="", html="", text="",
        test_sent_at=None, test_ok_at=None, test_hash="", content_hash="")


def mark_good(e):
    if not e.test_sent_at:
        raise ValueError("send a test first")
    Edition.objects.filter(pk=e.pk).update(test_ok_at=timezone.now())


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
    now = now or timezone.now()
    drafted = e.status in ("awaiting_approval", "sending", "sent", "partial")
    reviewed = e.client.article_set.filter(notion_status="Reviewed", missing_in_notion=False).count()
    picked = e.articles.count() if drafted else reviewed
    recipients = e.client.recipient_set.filter(active=True).count()
    fresh = bool(e.test_sent_at) and e.test_hash == e.content_hash
    out = [
        _step("theme", "Theme", "done" if e.theme.strip() else "optional", "" if e.theme.strip() else "empty: Claude picks"),
        _step("intro", "Intro", "done" if e.intro.strip() else "optional", "" if e.intro.strip() else "empty: Claude writes it"),
        _step("signoff", "Signoff", "done" if e.signoff.strip() else "optional", "" if e.signoff.strip() else "empty: Claude writes it"),
        _step("articles", "Articles picked", "done" if picked else "todo", f"{picked} {'in the letter' if drafted else 'Reviewed'}"),
        _step("recipients", "Recipients", "done" if recipients else "todo", f"{recipients} active"),
        _step("draft", "Drafted",
              "done" if drafted else "failed" if e.status == "draft_failed" else "todo",
              {"drafting": "running now", "draft_failed": "failed: Draft now to retry"}.get(e.status, "")),
        _step("test", "Test sent", "done" if fresh else "todo",
              "edited since the test: send again" if e.test_sent_at and not fresh else ""),
        _step("test_ok", "Test looks good", "done" if fresh and e.test_ok_at else "todo"),
        _step("approved", "Approved in Notion", "done" if e.notion_status in ("Approved", "Sent") or e.status in ("sending", "sent", "partial") else "todo"),
    ]
    if e.status in ("sent", "partial"):
        ds = e.delivery_set
        out.append(_step("sent", "Sent", "done" if e.status == "sent" else "failed",
                         f"{ds.filter(status='sent').count()} sent, {ds.exclude(status='sent').count()} not, "
                         f"{ds.filter(event__type='bounce').distinct().count()} bounced"))
    else:
        out.append(_step("sent", "Sent", "todo", timezone.localtime(e.send_at).strftime("%a %b %-d, %H:%M")))
    if e.missing_in_notion:
        out.insert(0, _step("notion", "Notion page", "failed", "deleted in Notion: this edition is ignored"))
    nxt = next((s for s in out if s["state"] in ("todo", "failed")), None)
    if nxt:
        nxt["next"] = True
    return out


def actions(e):
    """Which buttons the row shows. Draft now checks Notion for Reviewed articles when pressed (the mirror lags)."""
    has_reviewed = e.client.article_set.filter(notion_status="Reviewed", missing_in_notion=False).exists()
    drafted = e.status == "awaiting_approval"
    if e.missing_in_notion:
        return dict.fromkeys(("draft_now", "send_test", "mark_good", "redraft", "repick"), False)
    return {
        "draft_now": e.status in ("planning", "draft_failed"),
        "send_test": drafted,
        "mark_good": drafted and bool(e.test_sent_at) and e.test_hash == e.content_hash and not e.test_ok_at,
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
