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
