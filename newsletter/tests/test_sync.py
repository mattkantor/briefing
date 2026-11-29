from unittest.mock import patch

import pytest
from django.utils import timezone

from newsletter import sync
from newsletter.models import Article, Client, Edition, UnmatchedNotionRow
from newsletter.render import UnsupportedBlock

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


def ed_row(pid, title="T", subject="S", status="Draft"):
    return {
        "id": pid,
        "url": f"https://notion.so/{pid}",
        "properties": {
            "Title": {"title": [{"plain_text": title}]},
            "Subject": {"rich_text": [{"plain_text": subject}]},
            "Status": {"select": {"name": status}},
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


def mk_edition(client_, pid="e1", status="awaiting_approval"):
    return Edition.objects.create(client=client_, notion_page_id=pid, send_at=timezone.now(), status=status)


def test_edition_fields_mirrored(client_, settings):
    settings.NOTION_NEWSLETTERS_DB = "nl"
    e = mk_edition(client_)
    with patch("newsletter.sync.notion.query_database", return_value=[ed_row("e1", "New T", "New S", "Approved")]), patch(
        "newsletter.sync.notion.get_blocks", return_value=[]
    ):
        sync.sync_editions()
    e.refresh_from_db()
    assert (e.title, e.subject, e.notion_status) == ("New T", "New S", "Approved")


def test_articles_used_from_links(client_, settings):
    settings.NOTION_NEWSLETTERS_DB = "nl"
    a = Article.objects.create(client=client_, notion_page_id="a", link="https://a.com/1")
    Article.objects.create(client=client_, notion_page_id="b", link="https://b.com")
    e = mk_edition(client_)
    with patch("newsletter.sync.notion.query_database", return_value=[ed_row("e1")]), patch(
        "newsletter.sync.notion.get_blocks", return_value=[]
    ), patch("newsletter.sync.render.links", return_value=["https://a.com/1", "https://out.com"]):
        sync.sync_editions()
    assert set(e.articles.all()) == {a}


def test_sent_edition_articles_frozen(client_, settings):
    settings.NOTION_NEWSLETTERS_DB = "nl"
    a = Article.objects.create(client=client_, notion_page_id="a", link="https://a.com/1")
    e = mk_edition(client_, status="sent")
    e.articles.add(a)
    with patch("newsletter.sync.notion.query_database", return_value=[ed_row("e1")]), patch(
        "newsletter.sync.notion.get_blocks", return_value=[]
    ), patch("newsletter.sync.render.links", return_value=[]):
        sync.sync_editions()
    assert set(e.articles.all()) == {a}


def test_unsupported_block_leaves_articles(client_, settings):
    settings.NOTION_NEWSLETTERS_DB = "nl"
    a = Article.objects.create(client=client_, notion_page_id="a", link="https://a.com/1")
    e = mk_edition(client_)
    e.articles.add(a)
    with patch("newsletter.sync.notion.query_database", return_value=[ed_row("e1")]), patch(
        "newsletter.sync.notion.get_blocks", return_value=[]
    ), patch("newsletter.sync.render.links", side_effect=UnsupportedBlock("x")):
        sync.sync_editions()
    assert set(e.articles.all()) == {a}


def test_unmatched_row_recorded(client_, settings):
    settings.NOTION_NEWSLETTERS_DB = "nl"
    with patch("newsletter.sync.notion.query_database", return_value=[ed_row("zzz", "Orphan")]):
        sync.sync_editions()
        sync.sync_editions()
    assert UnmatchedNotionRow.objects.filter(notion_page_id="zzz").count() == 1


def test_sent_edition_subject_frozen(client_, settings):
    # the subject is part of the send snapshot; retries must not pick up later Notion edits
    settings.NOTION_NEWSLETTERS_DB = "nl"
    e = mk_edition(client_, status="partial")
    Edition.objects.filter(pk=e.pk).update(subject="Sent subject")
    with patch("newsletter.sync.notion.query_database", return_value=[ed_row("e1", subject="Edited later")]):
        sync.sync_editions()
    e.refresh_from_db()
    assert e.subject == "Sent subject"


def test_subject_kept_if_claimed_mid_sync(client_, settings):
    # send_due claims the edition after sync loaded it: the stale object must not overwrite the snapshot
    settings.NOTION_NEWSLETTERS_DB = "nl"
    e = mk_edition(client_, status="awaiting_approval")
    real = sync._select

    def claim_then_select(row, name):
        Edition.objects.filter(pk=e.pk).update(status="sending", subject="Snapshot")
        return real(row, name)

    with patch("newsletter.sync.notion.query_database", return_value=[ed_row("e1", subject="Edited", status="Approved")]), \
            patch("newsletter.sync._select", side_effect=claim_then_select), \
            patch("newsletter.sync.notion.get_blocks", return_value=[]):
        sync.sync_editions()
    e.refresh_from_db()
    assert e.subject == "Snapshot" and e.notion_status == "Approved" and e.status == "sending"


def test_signoff_and_content_hash_mirrored(client_, settings):
    from newsletter import render
    settings.NOTION_NEWSLETTERS_DB = "nl"
    e = mk_edition(client_)
    row = ed_row("e1", subject="Subj")
    row["properties"]["Signoff"] = {"rich_text": [{"plain_text": "Cheers, Matt"}]}
    row["properties"]["Preview text"] = {"rich_text": [{"plain_text": "Pv"}]}
    blocks = [{"type": "paragraph", "paragraph": {"rich_text": [{"type": "text", "plain_text": "Hi"}]}}]
    with patch("newsletter.sync.notion.query_database", return_value=[row]), \
         patch("newsletter.sync.notion.get_blocks", return_value=blocks):
        sync.sync_editions()
    e.refresh_from_db()
    assert e.signoff == "Cheers, Matt"
    assert e.content_hash == render.fingerprint("<p>Hi</p>", "Hi", "Subj", "Pv")


def test_sent_edition_hash_frozen(client_, settings):
    settings.NOTION_NEWSLETTERS_DB = "nl"
    e = mk_edition(client_, status="sent")
    Edition.objects.filter(pk=e.pk).update(content_hash="old")
    with patch("newsletter.sync.notion.query_database", return_value=[ed_row("e1")]), \
         patch("newsletter.sync.notion.get_blocks", return_value=[]):
        sync.sync_editions()
    e.refresh_from_db()
    assert e.content_hash == "old"


def test_edition_deleted_in_notion_flagged(client_, settings):
    settings.NOTION_NEWSLETTERS_DB = "nl"
    gone, kept = mk_edition(client_, "gone"), mk_edition(client_, "kept")
    with patch("newsletter.sync.notion.query_database", return_value=[ed_row("kept")]), \
         patch("newsletter.sync.notion.get_blocks", return_value=[]):
        sync.sync_editions()
    assert Edition.objects.get(pk=gone.pk).missing_in_notion
    assert not Edition.objects.get(pk=kept.pk).missing_in_notion
    with patch("newsletter.sync.notion.query_database", return_value=[ed_row("gone"), ed_row("kept")]), \
         patch("newsletter.sync.notion.get_blocks", return_value=[]):
        sync.sync_editions()  # restored from the trash
    assert not Edition.objects.get(pk=gone.pk).missing_in_notion


def test_sync_all_leaves_editions_alone(client_, settings):
    # editions live in Django now; only articles come from Notion
    settings.NOTION_NEWSLETTERS_DB = "nl"
    with patch("newsletter.sync.sync_articles") as sa, patch("newsletter.sync.sync_editions") as se:
        sync.sync_all()
    sa.assert_called_once_with(client_)
    se.assert_not_called()
