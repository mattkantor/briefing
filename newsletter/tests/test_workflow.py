from datetime import timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone

from newsletter import workflow
from newsletter.models import Article, Client, Delivery, Edition, Recipient, next_send_at

pytestmark = pytest.mark.django_db


@pytest.fixture
def ed():
    c = Client.objects.create(name="Acme")
    Recipient.objects.create(client=c, email="a@x.co")
    e = Edition.objects.create(client=c, notion_page_id="p1", send_at=next_send_at(c, timezone.now()),
                               status="awaiting_approval", notion_status="Approved", subject="S", preview_text="P",
                               theme="T", intro="I", signoff="Matt", test_sent_at=timezone.now(), test_hash="h", content_hash="h")
    used = Article.objects.create(client=c, notion_page_id="a1", link="https://a/1", notion_status="Shared")
    Article.objects.create(client=c, notion_page_id="a2", link="https://a/2", notion_status="Reviewed")
    Article.objects.create(client=c, notion_page_id="old", link="https://a/old", notion_status="Shared")  # last month
    Article.objects.create(client=c, notion_page_id="new", link="https://a/new", notion_status="New")
    e.articles.add(used)
    return e


@pytest.fixture
def n():
    with patch("newsletter.workflow.notion.update_page") as up, \
         patch("newsletter.workflow.notion.get_blocks", return_value=[{"id": "b1"}, {"id": "b2"}]), \
         patch("newsletter.workflow.notion.delete_block") as db:
        yield {"update": up, "delete": db}


def statuses(c):
    return dict(c.article_set.values_list("notion_page_id", "notion_status"))


@pytest.mark.parametrize("to", ["Reviewed", "New"])
def test_reset_touches_only_working_set(ed, n, to):
    workflow.reset(ed, to)
    assert statuses(ed.client) == {"a1": to, "a2": to, "old": "Shared", "new": "New"}
    touched = {c.args[0] for c in n["update"].call_args_list}
    assert touched == ({"p1", "a1"} if to == "Reviewed" else {"p1", "a1", "a2"})
    assert [c.args[0] for c in n["delete"].call_args_list] == ["b1", "b2"]
    ed.refresh_from_db()
    assert (ed.status, ed.notion_status, ed.subject, ed.preview_text, ed.test_sent_at, ed.test_hash) == \
        ("planning", "Planning", "", "", None, "")
    assert (ed.theme, ed.intro, ed.signoff) == ("T", "I", "Matt")  # Matt's words stay
    assert not ed.articles.exists()
    props = n["update"].call_args_list[0].args[1]
    assert props["Status"]["select"]["name"] == "Planning" and "Theme" not in props and "Signoff" not in props


@pytest.mark.parametrize("status", ["sending", "sent", "partial", "drafting", "draft_failed"])
def test_reset_refuses(ed, n, status):
    Edition.objects.filter(pk=ed.pk).update(status=status)
    with pytest.raises(ValueError):
        workflow.reset(ed, "New")
    n["update"].assert_not_called()
    assert Edition.objects.get(pk=ed.pk).status == status


def test_reset_notion_failure_leaves_it_unsendable(ed, n):
    n["delete"].side_effect = RuntimeError("notion down")
    with pytest.raises(RuntimeError):
        workflow.reset(ed, "Reviewed")
    assert Edition.objects.get(pk=ed.pk).status == "planning"  # send_due only takes awaiting_approval


def test_reset_retry_after_failure(ed, n):
    n["delete"].side_effect = [RuntimeError("x"), None, None]
    with pytest.raises(RuntimeError):
        workflow.reset(ed, "Reviewed")
    workflow.reset(Edition.objects.get(pk=ed.pk), "Reviewed")  # planning can be reset again
    assert Edition.objects.get(pk=ed.pk).subject == ""


def by_key(e):
    return {s["key"]: s for s in workflow.steps(e)}


def test_steps_next_and_stale_test(ed):
    s = by_key(ed)
    assert s["draft"]["state"] == "done" and s["test"]["state"] == "done"
    assert s["test_ok"].get("next") and s["approved"]["state"] == "done"
    Edition.objects.filter(pk=ed.pk).update(content_hash="edited")
    s = by_key(Edition.objects.get(pk=ed.pk))
    assert s["test"]["state"] == "todo" and s["test"].get("next") and "edited" in s["test"]["detail"]


def test_steps_planning(ed):
    Edition.objects.filter(pk=ed.pk).update(status="planning", theme="", notion_status="Planning", test_sent_at=None)
    ed.articles.clear()
    s = by_key(Edition.objects.get(pk=ed.pk))
    assert s["theme"]["state"] == "optional" and s["articles"]["state"] == "done" and "1 Reviewed" in s["articles"]["detail"]
    assert s["draft"].get("next")


def test_steps_sent_counts(ed):
    Edition.objects.filter(pk=ed.pk).update(status="partial", sent_at=timezone.now())
    Delivery.objects.create(edition=ed, recipient=ed.client.recipient_set.first(), status="failed")
    s = by_key(Edition.objects.get(pk=ed.pk))
    assert s["sent"]["state"] == "failed" and "0 sent, 1 not" in s["sent"]["detail"]


def test_mark_good_needs_test(ed):
    workflow.mark_good(ed)
    assert Edition.objects.get(pk=ed.pk).test_ok_at
    Edition.objects.filter(pk=ed.pk).update(test_sent_at=None)
    with pytest.raises(ValueError):
        workflow.mark_good(Edition.objects.get(pk=ed.pk))


def test_dashboard_edition_prefers_overdue_then_recent_sent(ed):
    now = timezone.now()
    c = ed.client
    assert workflow.dashboard_edition(c, now) == ed
    late = Edition.objects.create(client=c, send_at=now - timedelta(days=2), status="awaiting_approval")
    assert workflow.dashboard_edition(c, now) == late
    Edition.objects.filter(pk=late.pk).update(status="sent", sent_at=now - timedelta(days=1))
    assert workflow.dashboard_edition(c, now) == late
    Edition.objects.filter(pk=late.pk).update(sent_at=now - timedelta(days=8))
    assert workflow.dashboard_edition(c, now) == ed


def test_deleted_edition_hidden_and_inert(ed):
    Edition.objects.filter(pk=ed.pk).update(missing_in_notion=True)
    e = Edition.objects.get(pk=ed.pk)
    assert workflow.dashboard_edition(e.client, timezone.now()) is None
    assert not any(workflow.actions(e).values())
