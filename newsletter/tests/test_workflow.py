from datetime import date, timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone

from newsletter import emailhtml, workflow
from newsletter.models import Article, Client, Delivery, Edition, Recipient, next_send_at

pytestmark = pytest.mark.django_db
BODY = '<p>Hi <a href="https://a/1">one</a></p>'


@pytest.fixture
def ed():
    c = Client.objects.create(name="Acme")
    Recipient.objects.create(client=c, email="a@x.co")
    e = Edition.objects.create(client=c, send_at=next_send_at(c, timezone.now()), status="awaiting_approval",
                               body=BODY, subject="S", preview_text="P", theme="T", intro="I", signoff="Matt")
    Edition.objects.filter(pk=e.pk).update(test_sent_at=timezone.now(), test_hash=emailhtml.fingerprint(BODY, "S", "P"))
    Article.objects.create(client=c, notion_page_id="a1", link="https://a/1", notion_status="Reviewed")  # in the letter
    Article.objects.create(client=c, notion_page_id="a2", link="https://a/2", notion_status="Reviewed")  # picked, not used
    Article.objects.create(client=c, notion_page_id="old", link="https://a/old", notion_status="Shared")  # last month
    Article.objects.create(client=c, notion_page_id="new", link="https://a/new", notion_status="New")
    return Edition.objects.get(pk=e.pk)


@pytest.fixture
def n():
    with patch("newsletter.notion.update_page") as up:
        yield up


def statuses(c):
    return dict(c.article_set.values_list("notion_page_id", "notion_status"))


def fresh(e):
    return Edition.objects.get(pk=e.pk)


# --- save_letter ---

def test_save_cleans_and_clears_approval(ed):
    Edition.objects.filter(pk=ed.pk).update(approved_at=timezone.now())
    workflow.save_letter(fresh(ed), BODY + "<script>x</script>", " S ", "P")
    assert fresh(ed).approved_at  # cleans to the same letter: what the reader gets is unchanged, stays approved
    workflow.save_letter(fresh(ed), BODY + "<p>more</p><script>x</script>", "S", "P")
    e = fresh(ed)
    assert e.body == BODY + "<p>more</p>" and e.approved_at is None


@pytest.mark.parametrize("status", ["drafting", "sending", "sent", "partial"])
def test_save_refused_while_sending(ed, status):
    Edition.objects.filter(pk=ed.pk).update(status=status)
    with pytest.raises(ValueError):
        workflow.save_letter(fresh(ed), "<p>new</p>", "S2", "P")
    assert fresh(ed).body == BODY


def test_save_refused_if_claimed_meanwhile(ed):
    stale = fresh(ed)
    Edition.objects.filter(pk=ed.pk).update(status="sending")  # send_due claimed it after the page loaded
    with pytest.raises(ValueError):
        workflow.save_letter(stale, "<p>new</p>", "S", "P")
    assert fresh(ed).body == BODY


@pytest.mark.parametrize("status", ["planning", "draft_failed"])
def test_first_body_marks_drafted(ed, status):
    Edition.objects.filter(pk=ed.pk).update(status=status, body="")
    workflow.save_letter(fresh(ed), "<p></p>", "S", "P")
    assert fresh(ed).status == status  # empty letter: still not drafted
    workflow.save_letter(fresh(ed), "<p>by hand</p>", "S", "P")
    assert fresh(ed).status == "awaiting_approval"


# --- working set and reset ---

def test_working_set_is_links_plus_reviewed(ed):
    Article.objects.filter(notion_page_id="a1").update(notion_status="New")  # linked even if no longer ticked
    assert {a.notion_page_id for a in workflow.working_set(ed)} == {"a1", "a2"}


@pytest.mark.parametrize("to", ["Reviewed", "New"])
def test_reset_touches_only_working_set(ed, n, to):
    workflow.reset(ed, to)
    assert statuses(ed.client) == {"a1": to, "a2": to, "old": "Shared", "new": "New"}
    assert {c.args[0] for c in n.call_args_list} == (set() if to == "Reviewed" else {"a1", "a2"})
    e = fresh(ed)
    assert (e.status, e.body, e.subject, e.preview_text, e.test_sent_at, e.test_hash, e.approved_at) == \
        ("planning", "", "", "", None, "", None)
    assert (e.theme, e.intro, e.signoff) == ("T", "I", "Matt")


@pytest.mark.parametrize("status", ["sending", "sent", "partial", "drafting"])
def test_reset_refuses(ed, n, status):
    Edition.objects.filter(pk=ed.pk).update(status=status)
    with pytest.raises(ValueError):
        workflow.reset(fresh(ed), "New")
    n.assert_not_called()
    assert fresh(ed).status == status


def test_reset_from_failed_draft(ed, n):
    Edition.objects.filter(pk=ed.pk).update(status="draft_failed", send_error="x")
    workflow.reset(fresh(ed), "Reviewed")
    assert (fresh(ed).status, fresh(ed).send_error) == ("planning", "")


# --- approve / test ---

def test_approve_and_unapprove(ed):
    workflow.approve(ed)
    assert fresh(ed).approved_at
    workflow.unapprove(fresh(ed))
    assert fresh(ed).approved_at is None
    Edition.objects.filter(pk=ed.pk).update(subject=" ")
    with pytest.raises(ValueError):
        workflow.approve(fresh(ed))
    Edition.objects.filter(pk=ed.pk).update(subject="S", status="planning")
    with pytest.raises(ValueError):
        workflow.approve(fresh(ed))


def test_test_fresh_until_edit(ed):
    by = lambda e: {s["key"]: s for s in workflow.steps(e)}  # noqa: E731
    s = by(ed)
    assert s["test"]["state"] == "done" and s["test_ok"].get("next")
    workflow.save_letter(ed, BODY + "<p>more</p>", "S", "P")
    s = by(fresh(ed))
    assert s["test"]["state"] == "todo" and s["test"].get("next") and "edited" in s["test"]["detail"]
    assert not workflow.actions(fresh(ed))["mark_good"]


def test_mark_good_needs_fresh_test(ed):
    workflow.mark_good(ed)
    assert fresh(ed).test_ok_at
    Edition.objects.filter(pk=ed.pk).update(body="<p>edited</p>")
    with pytest.raises(ValueError):
        workflow.mark_good(fresh(ed))


# --- checklist ---

def by_key(e):
    return {s["key"]: s for s in workflow.steps(e)}


def test_steps_planning(ed):
    Edition.objects.filter(pk=ed.pk).update(status="planning", theme="", body="", test_sent_at=None)
    s = by_key(fresh(ed))
    assert s["theme"]["state"] == "optional" and s["articles"]["state"] == "done" and "2 Reviewed" in s["articles"]["detail"]
    assert s["draft"].get("next")


def test_steps_approved_and_send_error(ed):
    Edition.objects.filter(pk=ed.pk).update(approved_at=timezone.now(), test_ok_at=timezone.now())
    s = by_key(fresh(ed))
    assert s["approved"]["state"] == "done" and s["sent"].get("next")
    assert "1 in the letter" in s["articles"]["detail"]
    Edition.objects.filter(pk=ed.pk).update(approved_at=None, send_error="No active recipients")
    s = by_key(fresh(ed))
    assert s["sent"]["state"] == "failed" and "No active recipients" in s["sent"]["detail"]


def test_steps_sent_counts(ed):
    Edition.objects.filter(pk=ed.pk).update(status="partial", sent_at=timezone.now())
    Delivery.objects.create(edition=ed, recipient=ed.client.recipient_set.first(), status="failed")
    s = by_key(fresh(ed))
    assert s["sent"]["state"] == "failed" and "0 sent, 1 not" in s["sent"]["detail"]


def test_actions(ed):
    a = workflow.actions(ed)
    assert a["approve"] and not a["unapprove"] and a["send_test"] and a["redraft"] and not a["draft_now"]
    Edition.objects.filter(pk=ed.pk).update(approved_at=timezone.now())
    a = workflow.actions(fresh(ed))
    assert a["unapprove"] and not a["approve"]
    Edition.objects.filter(pk=ed.pk).update(status="sent")
    assert not any(workflow.actions(fresh(ed)).values())


# --- months ---

def test_months_and_issue(ed):
    c = ed.client
    jan = Edition.objects.create(client=c, send_at=timezone.now() + timedelta(days=60), status="planning")
    ms = workflow.months()
    m_ed = timezone.localtime(ed.send_at).date().replace(day=1)
    m_jan = timezone.localtime(jan.send_at).date().replace(day=1)
    assert m_ed in ms and m_jan in ms and ms == sorted(set(ms))
    assert workflow.issue(c, m_ed) == ed and workflow.issue(c, m_jan) == jan
    assert workflow.issue(c, date(2001, 1, 1)) is None
