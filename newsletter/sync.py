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
    for row in notion.query_database(settings.NOTION_NEWSLETTERS_DB):
        e = Edition.objects.filter(notion_page_id=row["id"]).first()
        if not e:
            UnmatchedNotionRow.objects.update_or_create(
                notion_page_id=row["id"],
                defaults=dict(notion_url=row.get("url", ""), title=_text(row, "Title")),
            )
            continue
        e.notion_url = row.get("url", "")
        e.title = _text(row, "Title")
        e.notion_status = _select(row, "Status")
        fields = ["notion_url", "title", "notion_status"]
        if e.status not in FROZEN:  # once claimed, subject is the send snapshot
            e.subject = _text(row, "Subject")
            fields.append("subject")
        e.save(update_fields=fields)
        if e.status in FROZEN:
            continue
        try:
            urls = render.links(notion.get_blocks(row["id"]))
        except render.UnsupportedBlock:
            continue  # send path reports the block error
        e.articles.set(Article.objects.filter(client=e.client, link__in=urls))


def sync_all():
    for c in Client.objects.filter(active=True):
        sync_articles(c)
    sync_editions()
