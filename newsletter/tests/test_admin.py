from datetime import timedelta

import pytest
from django.contrib.auth.models import User
from django.utils import timezone

from newsletter.models import Article, Client, Edition, Recipient, Run, next_send_at

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin_client(client):
    client.force_login(User.objects.create_superuser("m", "m@x.co", "pw"))
    c = Client.objects.create(name="Acme")
    Recipient.objects.create(client=c, email="a@x.co")
    Article.objects.create(client=c, notion_page_id="a1", title="T", notion_status="Reviewed", notion_url="https://n/a1")
    e = Edition.objects.create(client=c, send_at=next_send_at(c, timezone.now()), status="planning",
                               notion_url="https://n/e", theme="Estimating", intro="")
    Run.objects.create(kind="draft", client=c, finished=timezone.now(), exit_code=1, output="boom")
    Run.objects.create(kind="collect", started=timezone.now() - timedelta(hours=1))  # still running
    client.edition = e
    return client


def test_dashboard_shows_this_months_issue(admin_client):
    r = admin_client.get("/admin/")
    body = r.content.decode()
    assert r.status_code == 200
    assert "Acme" in body and "Planning" in body and "Filled" in body and "Empty" in body
    assert "Failed (1)" in body and "Running" in body
    assert "&lt;" not in body  # labels and links render as HTML, not escaped text


@pytest.mark.parametrize("model", ["client", "article", "edition", "recipient", "delivery", "run", "unmatchednotionrow"])
def test_changelists_render(admin_client, model):
    assert admin_client.get(f"/admin/newsletter/{model}/").status_code == 200


def test_edition_and_run_detail_render(admin_client):
    assert admin_client.get(f"/admin/newsletter/edition/{admin_client.edition.pk}/change/").status_code == 200
    run = Run.objects.get(kind="draft")
    r = admin_client.get(f"/admin/newsletter/run/{run.pk}/change/")
    assert r.status_code == 200 and "boom" in r.content.decode()


def test_search_works(admin_client):
    assert admin_client.get("/admin/newsletter/article/?q=T").status_code == 200
    assert admin_client.get("/admin/auth/user/").status_code == 200


from unittest.mock import patch  # noqa: E402


def in_window(admin_client, **kw):
    e = admin_client.edition
    Edition.objects.filter(pk=e.pk).update(send_at=timezone.now() + timedelta(days=3), notion_page_id="p1", **kw)
    return Edition.objects.get(pk=e.pk)


def test_checklist_shown_in_window(admin_client):
    in_window(admin_client)
    body = admin_client.get("/admin/").content.decode()
    assert "Articles picked" in body and "Draft now" in body and "3 days out" in body
    assert "Send test" not in body  # not drafted yet


def test_checklist_hidden_outside_window(admin_client):
    Edition.objects.filter(pk=admin_client.edition.pk).update(send_at=timezone.now() + timedelta(days=20))
    assert "Articles picked" not in admin_client.get("/admin/").content.decode()


def test_drafted_shows_test_and_reset_buttons(admin_client):
    in_window(admin_client, status="awaiting_approval")
    body = admin_client.get("/admin/").content.decode()
    assert "Send test" in body and "Redraft" in body and "Re-pick articles" in body and "Draft now" not in body


def test_action_requires_post_and_staff(admin_client, client):
    e = in_window(admin_client)
    assert admin_client.get(f"/admin/workflow/{e.pk}/draft_now/").status_code == 405
    client.logout()
    r = client.post(f"/admin/workflow/{e.pk}/draft_now/")
    assert r.status_code == 302 and "login" in r.url


def test_draft_now_enqueues(admin_client):
    e = in_window(admin_client)
    with patch("newsletter.views.tasks.draft_edition_task") as t, patch("newsletter.views.workflow.reset") as reset, \
         patch("newsletter.views.sync.sync_articles"):
        r = admin_client.post(f"/admin/workflow/{e.pk}/draft_now/", follow=True)
    t.assert_called_once_with(e.pk)
    reset.assert_called_once()
    assert "Drafting in the background" in r.content.decode()


def test_unavailable_action_refused(admin_client):
    e = in_window(admin_client)  # planning: no letter to test
    with patch("newsletter.views.sending.send_test") as st:
        r = admin_client.post(f"/admin/workflow/{e.pk}/send_test/", follow=True)
    st.assert_not_called()
    assert "isn" in r.content.decode() and "available right now" in r.content.decode()


def test_redraft_resets_then_drafts(admin_client):
    e = in_window(admin_client, status="awaiting_approval")
    with patch("newsletter.views.workflow.reset") as reset, patch("newsletter.views.tasks.draft_edition_task") as t:
        admin_client.post(f"/admin/workflow/{e.pk}/redraft/")
    assert reset.call_args.args[1] == "Reviewed"
    t.assert_called_once_with(e.pk)


def test_repick_error_reported(admin_client):
    e = in_window(admin_client, status="awaiting_approval")
    with patch("newsletter.views.workflow.reset", side_effect=RuntimeError("notion down")):
        r = admin_client.post(f"/admin/workflow/{e.pk}/repick/", follow=True)
    assert "notion down" in r.content.decode()


def test_edition_page_has_checklist_and_buttons(admin_client):
    e = in_window(admin_client, status="awaiting_approval")
    body = admin_client.get(f"/admin/newsletter/edition/{e.pk}/change/").content.decode()
    assert "Test looks good" in body and 'form="edition_form"' in body
    assert f'formaction="/admin/workflow/{e.pk}/send_test/"' in body


def test_action_returns_to_edition_page(admin_client):
    e = in_window(admin_client, status="awaiting_approval")
    page = f"/admin/newsletter/edition/{e.pk}/change/"
    with patch("newsletter.views.sending.send_test"):
        r = admin_client.post(f"/admin/workflow/{e.pk}/send_test/", HTTP_REFERER=f"http://testserver{page}")
    assert r.status_code == 302 and r.url.endswith(page)
    r = admin_client.post(f"/admin/workflow/{e.pk}/send_test/", HTTP_REFERER="https://evil.example/x")
    assert r.url == "/admin/"


def test_draft_now_without_reviewed_says_why(admin_client):
    e = in_window(admin_client)
    Article.objects.update(notion_status="New")
    body = admin_client.get("/admin/").content.decode()
    assert "Draft now" in body  # shown anyway: Notion may be ahead of the mirror
    with patch("newsletter.views.tasks.draft_edition_task") as t, patch("newsletter.views.sync.sync_articles") as sa:
        r = admin_client.post(f"/admin/workflow/{e.pk}/draft_now/", follow=True)
    sa.assert_called_once()
    t.assert_not_called()
    assert "no Reviewed articles" in r.content.decode()
