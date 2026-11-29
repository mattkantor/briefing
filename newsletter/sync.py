from django.conf import settings
from django.utils import timezone

from . import notion, render
from .models import Article, Client, Edition, UnmatchedNotionRow

FROZEN = ("sent", "partial", "sending")


def _prop(row, name):
    return (row.get("properties") or {}).get(name) or {}


def _url(row, name):
    return _prop(row, name).get("url") or ""


def _select(row, name):
    return (_prop(row, name).get("select") or {}).get("name", "")


def _date(row, name):
    start = (_prop(row, name).get("date") or {}).get("start")
    return start[:10] if start else None


def _text(row, name):
    return notion.plain(_prop(row, name))


def sync_articles(client):
    if not client.articles_db_id:
        return
    seen = []
    for row in notion.query_database(client.articles_db_id):
        seen.append(row["id"])
        Article.objects.update_or_create(
            notion_page_id=row["id"],
            defaults=dict(
                client=client,
                notion_url=row.get("url", ""),
                title=_text(row, "Title"),
                link=_url(row, "Link"),
                source=_text(row, "Source"),
                summary=_text(row, "Summary"),
                category=_select(row, "Category"),
                published=_date(row, "Published"),
                notion_status=_select(row, "Status"),
                last_synced=timezone.now(),
                missing_in_notion=False,
            ),
        )
    Article.objects.filter(client=client).exclude(notion_page_id__in=seen).update(missing_in_notion=True)


def sync_editions():
    if not settings.NOTION_NEWSLETTERS_DB:
        return
    rows = notion.query_database(settings.NOTION_NEWSLETTERS_DB)  # trashed pages aren't returned
    seen = [r["id"] for r in rows]
    Edition.objects.filter(notion_page_id__in=seen).update(missing_in_notion=False)
    Edition.objects.exclude(notion_page_id__in=seen).exclude(notion_page_id=None).update(missing_in_notion=True)
    for row in rows:
        e = Edition.objects.filter(notion_page_id=row["id"]).first()
        if not e:
            UnmatchedNotionRow.objects.update_or_create(
                notion_page_id=row["id"],
                defaults=dict(notion_url=row.get("url", ""), title=_text(row, "Title")),
            )
            continue
        # write by filter, never e.save(): send_due may claim the row after we loaded it
        Edition.objects.filter(pk=e.pk).update(
            notion_url=row.get("url", ""), title=_text(row, "Title"), notion_status=_select(row, "Status"),
            theme=_text(row, "Theme"), intro=_text(row, "Intro"), signoff=_text(row, "Signoff"),
        )
        # once claimed, subject and articles are the send snapshot
        subject, preview = _text(row, "Subject").strip(), _text(row, "Preview text").strip()
        if not Edition.objects.filter(pk=e.pk).exclude(status__in=FROZEN).update(
                subject=subject, preview_text=preview):
            continue
        try:
            blocks = notion.get_blocks(row["id"])
            urls = render.links(blocks)
            html, text = render.render(blocks)
        except render.UnsupportedBlock:
            continue  # send path reports the block error
        e.articles.set(Article.objects.filter(client=e.client, link__in=urls))
        Edition.objects.filter(pk=e.pk).exclude(status__in=FROZEN).update(
            content_hash=render.fingerprint(html, text, subject, preview))


def sync_all():
    """Articles only: editions live in Django (sync_editions is kept only until the Notion fields are dropped)."""
    for c in Client.objects.filter(active=True):
        sync_articles(c)
