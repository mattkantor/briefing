from unittest.mock import patch

import pytest

from newsletter import sync
from newsletter.models import Article, Client

pytestmark = pytest.mark.django_db


def art_row(pid, title, link="https://a.com/1"):
    return {
        "id": pid,
        "url": f"https://notion.so/{pid}",
        "properties": {
            "Title": {"title": [{"plain_text": title}]},
            "Link": {"url": link},
            "Source": {"rich_text": [{"plain_text": "Src"}]},
            "Summary": {"rich_text": [{"plain_text": "Sum"}]},
            "Published": {"date": {"start": "2026-11-20T10:00:00Z"}},
            "Category": {"select": {"name": "News"}},
            "Status": {"select": {"name": "New"}},
        },
    }




@pytest.fixture
def client_():
    return Client.objects.create(name="C", articles_db_id="db1")


def test_articles_upserted(client_):
    with patch("newsletter.sync.notion.query_database", return_value=[art_row("a", "One"), art_row("b", "Two", "https://b.com")]):
        sync.sync_articles(client_)
    a = Article.objects.get(notion_page_id="a")
    assert str(a.published) == "2026-11-20" and a.category == "News" and a.source == "Src"
    with patch("newsletter.sync.notion.query_database", return_value=[art_row("a", "One!"), art_row("b", "Two", "https://b.com")]):
        sync.sync_articles(client_)
    assert Article.objects.count() == 2
    assert Article.objects.get(notion_page_id="a").title == "One!"


def test_missing_flagged_not_deleted(client_):
    with patch("newsletter.sync.notion.query_database", return_value=[art_row("a", "One"), art_row("b", "Two")]):
        sync.sync_articles(client_)
    with patch("newsletter.sync.notion.query_database", return_value=[art_row("a", "One")]):
        sync.sync_articles(client_)
    assert Article.objects.get(notion_page_id="b").missing_in_notion
    assert not Article.objects.get(notion_page_id="a").missing_in_notion
    with patch("newsletter.sync.notion.query_database", return_value=[art_row("a", "One"), art_row("b", "Two")]):
        sync.sync_articles(client_)
    assert not Article.objects.get(notion_page_id="b").missing_in_notion


def test_sync_all_syncs_active_clients_articles(client_):
    Client.objects.create(name="Off", active=False)
    with patch("newsletter.sync.sync_articles") as sa:
        sync.sync_all()
    sa.assert_called_once_with(client_)
