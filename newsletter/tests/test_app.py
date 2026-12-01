from datetime import timedelta

import pytest
from django.contrib.auth.models import User
from django.utils import timezone

from newsletter.models import Client, Delivery, Edition, Event, Recipient, Run, next_send_at

pytestmark = pytest.mark.django_db


@pytest.fixture
def c():
    return Client.objects.create(name="Acme")


@pytest.fixture
def web(client, c):
    client.force_login(User.objects.create_superuser("m", "m@x.co", "pw"))
    return client


def month_of(dt):
    return f"{timezone.localtime(dt):%Y-%m}"


def test_anonymous_redirected_to_login(client, c):
    for url in ("/", "/activity/", f"/clients/{c.pk}/settings/"):
        r = client.get(url)
        assert r.status_code == 302 and "login" in r.url


def test_home_redirects_to_month_and_client(web, c):
    Client.objects.create(name="Zed")
    r = web.get("/")
    send = next_send_at(c, timezone.now())
    assert r.status_code == 302 and r.url == f"/{month_of(send)}/{c.pk}/"


def test_pages_render(web, c):
    e = Edition.objects.create(client=c, send_at=timezone.now() - timedelta(days=3), status="sent",
                               sent_at=timezone.now(), subject="Old one", body="<p>Sent letter</p>", html="<p>Sent letter</p>")
    Run.objects.create(kind="collect", finished=timezone.now(), exit_code=0, output="collected 4")
    for url in (f"/clients/{c.pk}/settings/", f"/clients/{c.pk}/recipients/", f"/clients/{c.pk}/past/",
                f"/editions/{e.pk}/", "/activity/", "/clients/new/"):
        r = web.get(url)
        assert r.status_code == 200, url
        assert "Acme" in r.content.decode(), url  # the sidebar lists the client everywhere
    assert "collected 4" in web.get("/activity/").content.decode()


def test_sidebar_shows_next_step(web, c):
    send = next_send_at(c, timezone.now())
    Edition.objects.create(client=c, send_at=send, status="planning")
    body = web.get(f"/clients/{c.pk}/settings/?month={month_of(send)}").content.decode()
    assert "Pick articles" in body  # nothing Reviewed yet: that is the next step


def test_add_and_edit_recipient(web, c):
    r = web.post(f"/clients/{c.pk}/recipients/", {"name": "Jane", "email": "jane@x.co", "reader_notes": "", "active": "on"})
    assert r.status_code == 302 and Recipient.objects.filter(client=c, email="jane@x.co").exists()
    r = web.post(f"/clients/{c.pk}/recipients/", {"name": "Dup", "email": "jane@x.co", "active": "on"})
    assert r.status_code == 200 and "already" in r.content.decode()
    assert Recipient.objects.filter(client=c).count() == 1
    rec = Recipient.objects.get(email="jane@x.co")
    r = web.post(f"/recipients/{rec.pk}/", {"name": "Jane D", "email": "jane@x.co", "reader_notes": "likes margins"})
    rec.refresh_from_db()
    assert r.status_code == 200 and rec.name == "Jane D" and rec.reader_notes == "likes margins" and not rec.active


def test_client_settings_and_new(web, c, monkeypatch):
    from newsletter import profile
    monkeypatch.setattr(profile, "create_page", lambda cl: "pg")
    r = web.post(f"/clients/{c.pk}/settings/", {"name": "Acme Co", "send_weekday": 1, "send_time": "09:00",
                                                "notion_page_id": "", "articles_db_id": "db", "active": "on"})
    c.refresh_from_db()
    assert r.status_code == 302 and c.name == "Acme Co" and c.articles_db_id == "db"
    r = web.post("/clients/new/", {"name": "Beta", "send_weekday": 1, "send_time": "09:00", "active": "on"})
    assert r.status_code == 302 and Client.objects.filter(name="Beta").exists()


def test_past_counts(web, c):
    a = Recipient.objects.create(client=c, email="a@x.co")
    b = Recipient.objects.create(client=c, email="b@x.co")
    e = Edition.objects.create(client=c, send_at=timezone.now() - timedelta(days=3), status="partial",
                               sent_at=timezone.now(), subject="Nov letter", html="<p>x</p>", body="<p>x</p>")
    da = Delivery.objects.create(edition=e, recipient=a, status="sent")
    Delivery.objects.create(edition=e, recipient=b, status="failed")
    Event.objects.create(delivery=da, type="open", occurred_at=timezone.now(), postmark_key="k1")
    Event.objects.create(delivery=da, type="click", url="https://x", occurred_at=timezone.now(), postmark_key="k2")
    body = web.get(f"/clients/{c.pk}/past/").content.decode()
    assert "Nov letter" in body
    page = web.get(f"/editions/{e.pk}/").content.decode()
    assert "a@x.co" in page and "b@x.co" in page and "<p>x</p>" in page


# --- the issue page ---

import json  # noqa: E402
from unittest.mock import patch  # noqa: E402

import httpx  # noqa: E402

from newsletter import emailhtml, postmark  # noqa: E402
from newsletter.models import Article  # noqa: E402


@pytest.fixture
def e(c):
    Recipient.objects.create(client=c, email="a@x.co")
    return Edition.objects.create(client=c, send_at=next_send_at(c, timezone.now()), status="awaiting_approval",
                                  body="<p>Dear all</p>", subject="Subj", preview_text="Pv", theme="Margins")


def page_url(ed):
    return f"/{month_of(ed.send_at)}/{ed.client.pk}/"


def test_issue_page_has_editor_and_checklist(web, e):
    body = web.get(page_url(e)).content.decode()
    assert 'id="editor"' in body and "&lt;p&gt;Dear all&lt;/p&gt;" in body  # the body, escaped into the data island
    assert 'value="Subj"' in body and "Test sent" in body and "Approve" in body


def test_start_this_issue(web, c):
    send = next_send_at(c, timezone.now())
    url = f"/{month_of(send)}/{c.pk}/"
    assert "Start this issue" in web.get(url).content.decode()
    r = web.post(url + "start/")
    assert r.status_code == 302
    ed = Edition.objects.get(client=c)
    assert ed.status == "planning" and ed.send_at == send


def test_save(web, e):
    r = web.post(f"/issues/{e.pk}/save/", {"body": "<p>New</p><script>x</script>", "subject": "S2", "preview": "P2"})
    e.refresh_from_db()
    assert r.status_code == 200 and json.loads(r.content)["saved"] and (e.body, e.subject) == ("<p>New</p>", "S2")


def test_save_returns_409_while_sending(web, e):
    Edition.objects.filter(pk=e.pk).update(status="sending")
    r = web.post(f"/issues/{e.pk}/save/", {"body": "<p>New</p>", "subject": "S", "preview": "P"})
    assert r.status_code == 409 and "locked" in json.loads(r.content)["error"]
    assert Edition.objects.get(pk=e.pk).body == "<p>Dear all</p>"


def test_approve_then_save_clears(web, e):
    r = web.post(f"/issues/{e.pk}/action/approve/")
    assert r.status_code == 200 and Edition.objects.get(pk=e.pk).approved_at
    assert "Unapprove" in r.content.decode()
    web.post(f"/issues/{e.pk}/save/", {"body": "<p>Changed</p>", "subject": "Subj", "preview": "Pv"})
    assert Edition.objects.get(pk=e.pk).approved_at is None


def test_action_unavailable_and_unknown(web, e):
    Edition.objects.filter(pk=e.pk).update(status="sent")
    r = web.post(f"/issues/{e.pk}/action/approve/")
    assert r.status_code == 200 and "available" in r.content.decode()
    assert web.post(f"/issues/{e.pk}/action/nope/").status_code == 404
    assert web.get(f"/issues/{e.pk}/action/approve/").status_code == 405


def test_draft_now_enqueues_and_refreshes(web, e):
    Edition.objects.filter(pk=e.pk).update(status="planning", body="")
    Article.objects.create(client=e.client, notion_page_id="a1", notion_status="Reviewed")
    with patch("newsletter.app.views.tasks.draft_edition_task") as t, patch("newsletter.app.views.sync.sync_articles"):
        r = web.post(f"/issues/{e.pk}/action/draft_now/")
    t.assert_called_once_with(e.pk)
    assert r.headers.get("HX-Refresh") == "true"


def test_fields_and_send_at(web, e):
    r = web.post(f"/issues/{e.pk}/fields/", {"theme": "New theme", "intro": "Hi", "signoff": "Matt",
                                             "send_at": "2026-12-15T09:30"})
    e.refresh_from_db()
    assert r.status_code == 200 and (e.theme, e.intro, e.signoff) == ("New theme", "Hi", "Matt")
    assert timezone.localtime(e.send_at).strftime("%Y-%m-%d %H:%M") == "2026-12-15 09:30"
    Edition.objects.filter(pk=e.pk).update(status="sending")
    r = web.post(f"/issues/{e.pk}/fields/", {"theme": "x", "intro": "", "signoff": "", "send_at": "2027-01-15T09:30"})
    assert timezone.localtime(Edition.objects.get(pk=e.pk).send_at).month == 12  # refused once sending
    assert "once sending has started" in r.content.decode()


def test_articles_tab_and_tick(web, e):
    new = Article.objects.create(client=e.client, notion_page_id="n1", title="Fresh story", notion_status="New",
                                 published=timezone.localdate())
    Article.objects.create(client=e.client, notion_page_id="s1", title="Old story", notion_status="Shared",
                           link="https://old", published=timezone.localdate())
    with patch("newsletter.app.views.sync.sync_articles") as sa:
        body = web.get(f"/issues/{e.pk}/articles/").content.decode()
    sa.assert_called_once()
    assert "Fresh story" in body
    with patch("newsletter.app.views.notion.update_page") as up:
        r = web.post(f"/articles/{new.pk}/tick/")
    assert r.status_code == 200 and up.call_args.args == ("n1", {"Status": {"select": {"name": "Reviewed"}}})
    assert Article.objects.get(pk=new.pk).notion_status == "Reviewed"
    with patch("newsletter.app.views.notion.update_page") as up:
        web.post(f"/articles/{new.pk}/tick/")
    assert Article.objects.get(pk=new.pk).notion_status == "New"


def test_tick_notion_error(web, e):
    a = Article.objects.create(client=e.client, notion_page_id="n1", title="T", notion_status="New")
    with patch("newsletter.app.views.notion.update_page", side_effect=httpx.ConnectError("down")):
        r = web.post(f"/articles/{a.pk}/tick/")
    assert r.status_code == 200 and "Notion" in r.content.decode()
    assert Article.objects.get(pk=a.pk).notion_status == "New"


def test_shared_cannot_be_ticked(web, e):
    a = Article.objects.create(client=e.client, notion_page_id="s1", title="T", notion_status="Shared")
    with patch("newsletter.app.views.notion.update_page") as up:
        web.post(f"/articles/{a.pk}/tick/")
    up.assert_not_called()
    assert Article.objects.get(pk=a.pk).notion_status == "Shared"


def test_preview_renders_or_falls_back(web, e):
    with patch("newsletter.app.views.postmark.render_preview", return_value="<html>RENDERED</html>") as rp:
        assert "RENDERED" in web.get(f"/issues/{e.pk}/preview/").content.decode()
    assert rp.call_args.args[0]["briefing_html"] == emailhtml.to_email("<p>Dear all</p>")
    with patch("newsletter.app.views.postmark.render_preview", side_effect=postmark.PostmarkRejected("no")):
        body = web.get(f"/issues/{e.pk}/preview/").content.decode()
    assert "Dear all" in body and "couldn't" in body


def test_preview_can_be_framed_by_the_app(web, e):
    with patch("newsletter.app.views.postmark.render_preview", return_value="<html>R</html>"):
        r = web.get(f"/issues/{e.pk}/preview/")
    assert r.headers["X-Frame-Options"] == "SAMEORIGIN"


def test_articles_in_letter_first(web, e):
    Edition.objects.filter(pk=e.pk).update(body='<p><a href="https://in">x</a></p>')
    today = timezone.localdate()
    Article.objects.create(client=e.client, notion_page_id="n", title="NEWONE", notion_status="New", published=today)
    Article.objects.create(client=e.client, notion_page_id="i", title="INLETTER", link="https://in", notion_status="Reviewed",
                           published=today - timedelta(days=9))
    with patch("newsletter.app.views.sync.sync_articles"):
        body = web.get(f"/issues/{e.pk}/articles/").content.decode()
    assert body.index("INLETTER") < body.index("NEWONE") and "in the letter" in body


def test_fields_form_outside_the_swapped_checklist(web, e):
    body = web.get(page_url(e)).content.decode()
    checklist = body[body.index('id="checklist"'):]
    checklist = checklist[:checklist.index('id="fields"')] if 'id="fields"' in checklist else checklist
    assert 'name="intro"' not in checklist  # a checklist refresh must not wipe unsaved Intro text
    assert 'id="fields"' in body and 'name="intro"' in body and "Theme &amp; intro" in body


def test_save_refused_when_status_changed_since_load(web, e):
    # the editor says which status it loaded; a save from before a draft can't overwrite the new draft
    Edition.objects.filter(pk=e.pk).update(status="planning", body="")
    r = web.post(f"/issues/{e.pk}/save/", {"body": "<p>mine</p>", "subject": "S", "preview": "P", "status": "planning"})
    assert r.status_code == 200 and json.loads(r.content)["status"] == "awaiting_approval"
    Edition.objects.filter(pk=e.pk).update(body="<p>fresh draft</p>")
    r = web.post(f"/issues/{e.pk}/save/", {"body": "<p>old</p>", "subject": "S", "preview": "P", "status": "planning"})
    assert r.status_code == 409 and Edition.objects.get(pk=e.pk).body == "<p>fresh draft</p>"


def test_settings_copies_changed_profile_to_notion(web, c, monkeypatch):
    from newsletter import profile
    pushed = []
    monkeypatch.setattr(profile, "push", lambda cl: pushed.append(cl.profile))
    data = {"name": "Acme", "send_weekday": 1, "send_time": "09:00", "notion_page_id": "pg", "active": "on",
            "profile": "- Industry: x"}
    web.post(f"/clients/{c.pk}/settings/", data)
    web.post(f"/clients/{c.pk}/settings/", {**data, "profile": ""})  # cleared on purpose: copied
    web.post(f"/clients/{c.pk}/settings/", {**data, "profile": ""})  # blank and untouched: Notion left alone
    assert pushed == ["- Industry: x", ""]


def test_settings_keeps_profile_when_notion_fails(web, c, monkeypatch):
    from newsletter import profile
    def boom(cl): raise RuntimeError("Notion down")
    monkeypatch.setattr(profile, "push", boom)
    r = web.post(f"/clients/{c.pk}/settings/", {"name": "Acme", "send_weekday": 1, "send_time": "09:00",
                                                "notion_page_id": "pg", "active": "on", "profile": "kept"}, follow=True)
    c.refresh_from_db()
    assert c.profile == "kept" and "copy the profile to Notion (Notion down)" in r.content.decode()


def test_profile_research_queues_and_shows_suggestion(web, c, monkeypatch):
    from newsletter import tasks
    queued = []
    monkeypatch.setattr(tasks, "research_profile_task", lambda pk, notes: queued.append((pk, notes)))
    r = web.post(f"/clients/{c.pk}/profile/research/", {"profile": "acme.com"})
    assert queued == [(c.pk, "acme.com")] and "Researching" in r.content.decode()
    Client.objects.filter(pk=c.pk).update(profile_suggestion="- Industry: widgets")
    page = web.get(f"/clients/{c.pk}/settings/").content.decode()
    assert "- Industry: widgets" in page and "Use this" in page
    web.post(f"/clients/{c.pk}/profile/discard/")
    c.refresh_from_db()
    assert c.profile_suggestion == "" and c.profile == ""  # nothing saved until you press Save


def test_profile_status_shows_failure(web, c):
    Run.objects.create(kind="profile", client=c, finished=timezone.now(), exit_code=1, output="search failed")
    body = web.get(f"/clients/{c.pk}/profile/").content.decode()
    assert "search failed" in body and "Try again" in body


def test_new_client_gets_a_notion_page_then_a_database_from_topics(web, monkeypatch):
    from newsletter import profile
    calls = []
    monkeypatch.setattr(profile, "create_page", lambda cl: calls.append("page") or "pg1")
    monkeypatch.setattr(profile, "create_articles_db", lambda cl, topics: calls.append(("db", topics)) or "db1")
    monkeypatch.setattr(profile, "add_topics", lambda cl, topics: calls.append(("add", topics)))
    monkeypatch.setattr(profile, "push", lambda cl: calls.append("push"))
    base = {"name": "Gamma", "send_weekday": 1, "send_time": "09:00", "active": "on"}
    web.post("/clients/new/", {**base, "profile": "gamma.com"})
    g = Client.objects.get(name="Gamma")
    assert calls == ["page"] and g.notion_page_id == "pg1" and g.articles_db_id == ""
    page = web.get(f"/clients/{g.pk}/settings/").content.decode()
    assert "Topics:" in page  # tells you how to get the database
    calls.clear()
    web.post(f"/clients/{g.pk}/settings/", {**base, "notion_page_id": "pg1",
                                           "profile": "- Industry: x\n- Topics: Rates, Fraud & Scams"})
    g.refresh_from_db()
    assert calls == ["push", ("db", ["Rates", "Fraud & Scams"])] and g.articles_db_id == "db1"
    calls.clear()
    web.post(f"/clients/{g.pk}/settings/", {**base, "notion_page_id": "pg1", "articles_db_id": "db1",
                                           "profile": "- Topics: Rates, Lending"})
    assert calls == ["push", ("add", ["Rates", "Lending"])]


def test_new_client_saved_when_notion_fails(web, monkeypatch):
    from newsletter import profile
    def boom(cl): raise RuntimeError("Notion down")
    monkeypatch.setattr(profile, "create_page", boom)
    r = web.post("/clients/new/", {"name": "Delta", "send_weekday": 1, "send_time": "09:00", "active": "on"}, follow=True)
    assert Client.objects.filter(name="Delta", notion_page_id="").exists() and "Notion down" in r.content.decode()


def test_collect_now_queues_one_client(web, c, monkeypatch):
    from newsletter import tasks
    queued = []
    monkeypatch.setattr(tasks, "collect_client_task", lambda pk: queued.append(pk))
    c.articles_db_id = "db"
    c.save()
    r = web.post(f"/clients/{c.pk}/collect/", follow=True)
    assert queued == [c.pk] and "Collecting articles" in r.content.decode()
    assert "Collect articles now" in web.get(f"/clients/{c.pk}/settings/").content.decode()


def test_new_articles_db_starts_a_collect(web, c, monkeypatch):
    from newsletter import profile, tasks
    queued = []
    monkeypatch.setattr(tasks, "collect_client_task", lambda pk: queued.append(pk))
    monkeypatch.setattr(profile, "push", lambda cl: None)
    monkeypatch.setattr(profile, "create_articles_db", lambda cl, t: "db9")
    web.post(f"/clients/{c.pk}/settings/", {"name": "Acme", "send_weekday": 1, "send_time": "09:00", "active": "on",
                                           "notion_page_id": "pg", "profile": "- Topics: Rates"})
    assert queued == [c.pk]


def test_articles_grouped_by_value(web, e):
    today = timezone.localdate()
    mk = lambda pid, title, impact="", status="New": Article.objects.create(
        client=e.client, notion_page_id=pid, title=title, notion_status=status, published=today, impact=impact)
    mk("u", "UNRATED")
    mk("l", "LOWONE", "Value: Low - meh")
    mk("h", "HIGHONE", "Value: High - big\nImpact: Saves money.\nAction: None.")
    mk("s", "USEDONE", "Value: High - big", status="Shared")
    with patch("newsletter.app.views.sync.sync_articles"):
        body = web.get(f"/issues/{e.pk}/articles/").content.decode()
    order = [body.index(t) for t in ("High value", "HIGHONE", "Low value", "LOWONE", "Not rated yet", "UNRATED", "Already used", "USEDONE")]
    assert order == sorted(order)
    assert "Medium value" not in body and "Why it matters" in body and "What to do" not in body


def test_reader_page(web, e):
    Article.objects.create(client=e.client, notion_page_id="r1", title="README STORY", link="https://orig.example/x",
                           notion_status="New", published=timezone.localdate(), impact="Value: High - big\nImpact: Saves money.")
    with patch("newsletter.app.views.sync.sync_articles"):
        body = web.get(f"/issues/{e.pk}/read/").content.decode()
    assert "README STORY" in body and "https://orig.example/x" in body and 'id="pane"' in body
    with patch("newsletter.app.views.sync.sync_articles"):
        assert f"/issues/{e.pk}/read/" in web.get(f"/{timezone.localtime(e.send_at):%Y-%m}/{e.client.pk}/").content.decode()


def test_articles_tab_without_an_issue(web, c):
    old = timezone.localdate() - timedelta(days=200)
    a = Article.objects.create(client=c, notion_page_id="o1", title="OLD KNOWLEDGE", notion_status="Shared", published=old,
                               impact="Value: High - big")
    with patch("newsletter.app.views.sync.sync_articles"):
        body = web.get(f"/clients/{c.pk}/articles/").content.decode()
    assert "OLD KNOWLEDGE" in body and "High value" in body and "/tick/" not in body and "Your notes" in body
    assert web.post(f"/articles/{a.pk}/notes/", {"notes": " worth a call "}).status_code == 204
    assert Article.objects.get(pk=a.pk).notes == "worth a call"
