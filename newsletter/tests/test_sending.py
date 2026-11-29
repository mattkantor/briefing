from datetime import timedelta
from unittest.mock import patch

import httpx
import pytest
from django.core.management import CommandError, call_command
from django.test import RequestFactory
from django.utils import timezone

from newsletter import emailhtml, postmark, sending
from newsletter.admin import EditionAdmin
from newsletter.models import Article, Client, Delivery, Edition, Recipient

pytestmark = pytest.mark.django_db

BODY = '<p>Hi <a href="https://a/1">story</a></p><div data-callout><p>Note</p></div>'


@pytest.fixture
def ed():
    c = Client.objects.create(name="C")
    Recipient.objects.create(client=c, email="a@x.com")
    Recipient.objects.create(client=c, email="b@x.com")
    Recipient.objects.create(client=c, email="off@x.com", active=False)
    Article.objects.create(client=c, notion_page_id="art1", link="https://a/1", notion_status="Reviewed")
    Article.objects.create(client=c, notion_page_id="art2", link="https://a/2", notion_status="Reviewed")  # not in the letter
    return Edition.objects.create(client=c, status="awaiting_approval", send_at=timezone.now() - timedelta(minutes=1),
                                  body=BODY, subject="Hello", preview_text="Worth a look", approved_at=timezone.now())


@pytest.fixture
def m(settings):
    settings.SEND_ENABLED = True
    settings.POSTMARK_SERVER_TOKEN = "tok"
    settings.FROM_EMAIL = "matt@x.com"
    settings.TEST_TO = "test@x.com"
    with patch("newsletter.notion.update_page") as up, \
            patch("newsletter.postmark.send_email", side_effect=lambda to, *a: f"id-{to}") as se:
        yield type("M", (), dict(update_page=up, send=se))


def recipients(m):
    return sorted(c.args[0] for c in m.send.call_args_list)


def test_not_before_send_at(ed, m):
    Edition.objects.filter(pk=ed.pk).update(send_at=timezone.now() + timedelta(minutes=5))
    assert sending.send_due() == 0
    m.send.assert_not_called()


def test_approved_late_sends(ed, m):
    Edition.objects.filter(pk=ed.pk).update(send_at=timezone.now() - timedelta(days=2))
    assert sending.send_due() == 1
    ed.refresh_from_db()
    assert ed.status == "sent" and ed.sent_at
    assert recipients(m) == ["a@x.com", "b@x.com"]
    assert Delivery.objects.filter(edition=ed, status="sent").count() == 2
    assert Delivery.objects.get(edition=ed, recipient__email="a@x.com").postmark_id == "id-a@x.com"


def test_send_requires_approved_at(ed, m):
    Edition.objects.filter(pk=ed.pk).update(approved_at=None)
    assert sending.send_due() == 0
    m.send.assert_not_called()
    assert Edition.objects.get(pk=ed.pk).status == "awaiting_approval"


def test_twice_sends_once(ed, m):
    sending.send_due()
    sending.send_due()
    assert recipients(m) == ["a@x.com", "b@x.com"]


def test_send_disabled_changes_nothing(ed, m, settings):
    settings.SEND_ENABLED = False
    assert sending.send_due() == 0
    m.send.assert_not_called()
    ed.refresh_from_db()
    assert ed.status == "awaiting_approval" and not Delivery.objects.exists()


def test_missing_config_refuses(ed, m, settings):
    settings.POSTMARK_SERVER_TOKEN = ""
    assert sending.send_due() == 0
    m.send.assert_not_called()


@pytest.mark.parametrize("change,err", [
    (dict(subject="  "), "Subject is empty"),
    (dict(body="<script>x</script>"), "The letter is empty"),
])
def test_send_error_unapproves(ed, m, change, err):
    Edition.objects.filter(pk=ed.pk).update(**change)
    assert sending.send_due() == 0
    ed.refresh_from_db()
    assert (ed.status, ed.approved_at, ed.send_error) == ("awaiting_approval", None, err)
    m.send.assert_not_called()


def test_no_active_recipients_fails(ed, m):
    Recipient.objects.update(active=False)
    sending.send_due()
    ed.refresh_from_db()
    assert ed.status == "awaiting_approval" and ed.send_error == "No active recipients" and ed.approved_at is None
    m.send.assert_not_called()


def test_reapprove_after_failure_picked_up(ed, m):
    Recipient.objects.update(active=False)
    sending.send_due()
    Recipient.objects.update(active=True)
    assert sending.send_due() == 0  # not approved any more
    Edition.objects.filter(pk=ed.pk).update(approved_at=timezone.now(), send_error="")
    assert sending.send_due() == 1


def test_snapshot_is_email_html(ed, m):
    sending.send_due()
    ed.refresh_from_db()
    assert ed.html == emailhtml.to_email(BODY) and ed.text == emailhtml.to_text(BODY)
    model = m.send.call_args.args[1]
    assert model["briefing_html"] == ed.html and '<table role="presentation"' in model["briefing_html"]
    assert model["subject"] == "Hello" and model["preview_text"] == "Worth a look"


def test_send_marks_shared_from_snapshot(ed, m):
    sending.send_due()
    ed.refresh_from_db()
    assert [a.link for a in ed.articles.all()] == ["https://a/1"]
    st = dict(Article.objects.values_list("notion_page_id", "notion_status"))
    assert st == {"art1": "Shared", "art2": "Reviewed"}
    assert [c.args for c in m.update_page.call_args_list] == [("art1", {"Status": {"select": {"name": "Shared"}}})]


def test_shared_marking_failure_does_not_block(ed, m):
    m.update_page.side_effect = httpx.ConnectError("down")
    assert sending.send_due() == 1
    assert Edition.objects.get(pk=ed.pk).status == "sent"
    assert Article.objects.get(notion_page_id="art1").notion_status == "Reviewed"  # unchanged: Notion still says so


def test_partial(ed, m):
    def send(to, *a):
        if to == "a@x.com":
            raise postmark.PostmarkRejected("422: bad address")
        return "id-b"
    m.send.side_effect = send
    sending.send_due()
    ed.refresh_from_db()
    assert ed.status == "partial"
    a = Delivery.objects.get(recipient__email="a@x.com")
    assert a.status == "failed" and "bad address" in a.error
    assert Delivery.objects.get(recipient__email="b@x.com").status == "sent"


def test_timeout_stays_pending(ed, m):
    def send(to, *a):
        if to == "a@x.com":
            raise httpx.ReadTimeout("slow")
        return "id-b"
    m.send.side_effect = send
    sending.send_due()
    a = Delivery.objects.get(recipient__email="a@x.com")
    assert a.status == "pending" and "slow" in a.error
    ed.refresh_from_db()
    assert ed.status == "partial"


def test_unexpected_error_stays_pending(ed, m):
    m.send.side_effect = lambda to, *a: (_ for _ in ()).throw(ValueError("weird")) if to == "a@x.com" else "id-b"
    sending.send_due()
    assert Delivery.objects.get(recipient__email="a@x.com").status == "pending"
    assert Delivery.objects.get(recipient__email="b@x.com").status == "sent"


def test_retry_only_failed(ed, m):
    c = ed.client
    r3 = Recipient.objects.create(client=c, email="c@x.com")

    def send(to, *a):
        if to == "a@x.com":
            raise postmark.PostmarkRejected("500: later")
        if to == "c@x.com":
            raise httpx.ConnectError("net")
        return "id-" + to
    m.send.side_effect = send
    sending.send_due()
    m.send.reset_mock()
    m.send.side_effect = lambda to, *a: "id-" + to
    assert sending.retry_failed(ed) == 1
    assert recipients(m) == ["a@x.com"]
    assert Delivery.objects.get(recipient=r3).status == "pending"
    ed.refresh_from_db()
    assert ed.status == "partial"


def test_retry_clears_partial(ed, m):
    m.send.side_effect = lambda to, *a: (_ for _ in ()).throw(postmark.PostmarkRejected("x")) if to == "a@x.com" else "id"
    sending.send_due()
    m.send.side_effect = lambda to, *a: "id"
    assert sending.retry_failed(ed) == 1
    ed.refresh_from_db()
    assert ed.status == "sent"


def test_retry_ignores_unsent_edition(ed, m):
    assert sending.retry_failed(ed) == 0
    ed.refresh_from_db()
    assert ed.status == "awaiting_approval"


def test_snapshot_used_on_retry(ed, m):
    m.send.side_effect = lambda to, *a: (_ for _ in ()).throw(postmark.PostmarkRejected("x")) if to == "a@x.com" else "id"
    sending.send_due()
    ed.refresh_from_db()
    Edition.objects.filter(pk=ed.pk).update(body="<p>Changed</p>")  # subject/preview can't change: save_letter locks sent editions
    m.send.reset_mock()
    m.send.side_effect = lambda to, *a: "id"
    sending.retry_failed(ed)
    to, model = m.send.call_args.args
    assert to == "a@x.com"
    assert (model["subject"], model["preview_text"], model["briefing_html"], model["briefing_text"]) == \
        ("Hello", "Worth a look", ed.html, ed.text)


def test_send_test_only_test_to(ed, m):
    Edition.objects.filter(pk=ed.pk).update(approved_at=None)
    call_command("send_test", str(ed.pk))
    to, model = m.send.call_args.args
    assert m.send.call_count == 1 and to == "test@x.com" and model["subject"] == "[TEST] Hello"
    assert model["briefing_html"] == emailhtml.to_email(BODY) and model["preview_text"] == "Worth a look"
    assert not Delivery.objects.exists()
    ed.refresh_from_db()
    assert ed.status == "awaiting_approval" and ed.html == ""
    assert ed.test_sent_at and ed.test_ok_at is None and ed.test_hash == emailhtml.fingerprint(BODY, "Hello", "Worth a look")
    m.update_page.assert_not_called()


def test_send_test_refuses_without_test_to(ed, m, settings):
    settings.TEST_TO = ""
    with pytest.raises(CommandError):
        call_command("send_test", str(ed.pk))
    m.send.assert_not_called()




def test_postmark_send_email(settings):
    settings.POSTMARK_SERVER_TOKEN, settings.FROM_EMAIL, settings.FROM_NAME = "tok", "m@x.com", "Matt"
    req = httpx.Request("POST", "https://api.postmarkapp.com/email")
    with patch("newsletter.postmark.httpx.post", return_value=httpx.Response(200, json={"ErrorCode": 0, "MessageID": "mid"}, request=req)) as p:
        assert postmark.send_email("a@x.com", {"subject": "S"}) == "mid"
    assert p.call_args.args[0].endswith("/email/withTemplate")
    body = p.call_args.kwargs["json"]
    assert body["From"] == "Matt <m@x.com>" and body["To"] == "a@x.com"
    assert body["TemplateAlias"] == "next-version-briefing" and body["TemplateModel"] == {"subject": "S"}
    assert "Subject" not in body and "HtmlBody" not in body
    assert body["TrackOpens"] is True and body["TrackLinks"] == "HtmlAndText" and body["MessageStream"] == "outbound"
    assert p.call_args.kwargs["headers"]["X-Postmark-Server-Token"] == "tok"
    with patch("newsletter.postmark.httpx.post", return_value=httpx.Response(422, text="nope", request=req)):
        with pytest.raises(postmark.PostmarkRejected, match="422: nope"):
            postmark.send_email("a@x.com", {})
    with patch("newsletter.postmark.httpx.post", return_value=httpx.Response(200, json={"ErrorCode": 406, "Message": "inactive"}, request=req)):
        with pytest.raises(postmark.PostmarkRejected, match="inactive"):
            postmark.send_email("a@x.com", {})


def fail_a(m):
    m.send.side_effect = lambda to, *a: (_ for _ in ()).throw(postmark.PostmarkRejected("x")) if to == "a@x.com" else "id"


@pytest.mark.parametrize("off", ["SEND_ENABLED", "POSTMARK_SERVER_TOKEN", "FROM_EMAIL"])
def test_retry_blocked_when_sending_off(ed, m, settings, off):
    fail_a(m)
    sending.send_due()
    m.send.reset_mock()
    setattr(settings, off, False if off == "SEND_ENABLED" else "")
    assert sending.retry_failed(ed) == 0
    m.send.assert_not_called()
    assert Delivery.objects.get(recipient__email="a@x.com").status == "failed"


def test_admin_retry_warns_when_sending_off(ed, m, settings):
    fail_a(m)
    sending.send_due()
    m.send.reset_mock()
    settings.SEND_ENABLED = False
    admin_ = EditionAdmin(Edition, None)
    with patch.object(admin_, "message_user") as mu:
        admin_.retry_failed_deliveries(RequestFactory().post("/"), Edition.objects.all())
    m.send.assert_not_called()
    assert "SEND_ENABLED is off" in mu.call_args.args[1]


def test_retry_skips_row_claimed_by_other_runner(ed, m):
    m.send.side_effect = lambda to, *a: (_ for _ in ()).throw(postmark.PostmarkRejected("x"))
    sending.send_due()
    m.send.reset_mock()
    m.send.side_effect = lambda to, *a: "id"
    real = Delivery.objects.filter

    def racing_filter(*a, **kw):
        # the other runner claims b's row between our read of the failed list and our claim
        if kw.get("status") == "failed" and "pk" in kw:
            Delivery.objects.filter(recipient__email="b@x.com").update(status="pending")
        return real(*a, **kw)
    with patch.object(Delivery.objects, "filter", side_effect=racing_filter):
        assert sending.retry_failed(ed) == 1
    assert recipients(m) == ["a@x.com"]


def test_retry_keeps_original_sent_at(ed, m):
    fail_a(m)
    sending.send_due()
    ed.refresh_from_db()
    first = ed.sent_at
    m.send.side_effect = lambda to, *a: "id"
    sending.retry_failed(ed)
    ed.refresh_from_db()
    assert ed.sent_at == first and ed.status == "sent"


def test_claimed_elsewhere_skipped(ed, m):
    Edition.objects.filter(pk=ed.pk).update(status="sending")
    assert sending.send_due() == 0
    m.send.assert_not_called()


@pytest.mark.parametrize("code,exc", [(503, httpx.TransportError), (422, postmark.PostmarkRejected)])
def test_postmark_5xx_is_unknown_4xx_rejected(settings, code, exc):
    resp = httpx.Response(code, text="err", request=httpx.Request("POST", postmark.BASE + "/email"))
    with patch("newsletter.postmark.httpx.post", return_value=resp), pytest.raises(exc):
        postmark.send_email("a@b.co", {"subject": "s"})


def test_template_model_per_recipient(ed, m, settings):
    settings.BRIEFING_MAILING_ADDRESS = "1 Main St"
    Recipient.objects.filter(email="a@x.com").update(name="Jane Smith")
    sending.send_due()
    models = {c.args[0]: c.args[1] for c in m.send.call_args_list}
    a, b = models["a@x.com"], models["b@x.com"]
    assert a["recipient_name"] == "Jane Smith" and b["recipient_name"] == "b@x.com"  # no name: their email
    assert a["company_name"] == "C" and a["mailing_address"] == "1 Main St"
    assert a["edition"] == f"{timezone.localtime(ed.send_at):%B %Y}".upper()
    assert a["unsubscribe_url"] == "mailto:matt@x.com?subject=Unsubscribe"
    assert a["briefing_html"] == b["briefing_html"] and "<p>Hi " in a["briefing_html"]


def test_send_test_refuses_undrafted(ed, m):
    Edition.objects.filter(pk=ed.pk).update(body="", status="planning")
    with pytest.raises(CommandError, match="no letter"):
        call_command("send_test", str(ed.pk))
    m.send.assert_not_called()


def test_render_preview(settings):
    settings.POSTMARK_SERVER_TOKEN, settings.POSTMARK_TEMPLATE = "tok", "briefing"
    postmark._template.cache_clear()
    req = httpx.Request("GET", postmark.BASE)
    tpl = httpx.Response(200, json={"Subject": "{{subject}}", "HtmlBody": "<b>{{{briefing_html}}}</b>", "TextBody": "t",
                                    "LayoutTemplate": "base", "TemplateType": "Standard"}, request=req)
    ok = httpx.Response(200, json={"AllContentIsValid": True, "HtmlBody": {"ContentIsValid": True, "RenderedContent": "<b>hi</b>"}}, request=req)
    with patch("newsletter.postmark.httpx.get", return_value=tpl) as g, patch("newsletter.postmark.httpx.post", return_value=ok) as p:
        assert postmark.render_preview({"briefing_html": "hi"}) == "<b>hi</b>"
        postmark.render_preview({"briefing_html": "hi"})
    assert g.call_count == 1 and g.call_args.args[0].endswith("/templates/briefing")  # cached
    body = p.call_args.kwargs["json"]
    assert body["HtmlBody"] == "<b>{{{briefing_html}}}</b>" and body["LayoutTemplate"] == "base"
    assert body["TestRenderModel"] == {"briefing_html": "hi"} and p.call_args.args[0].endswith("/templates/validate")
    bad = httpx.Response(200, json={"AllContentIsValid": False, "HtmlBody": {"ContentIsValid": False, "RenderedContent": None,
                                    "ValidationErrors": [{"Message": "bad"}]}}, request=req)
    with patch("newsletter.postmark.httpx.get", return_value=tpl), patch("newsletter.postmark.httpx.post", return_value=bad):
        with pytest.raises(postmark.PostmarkRejected, match="bad"):
            postmark.render_preview({})
    postmark._template.cache_clear()


def test_greeting_names_each_reader(ed, m):
    Edition.objects.filter(pk=ed.pk).update(body="<p>Hi {first_name}, quick one.</p><p>More.</p>")
    Recipient.objects.filter(email="a@x.com").update(name="Jane <Smith>")
    sending.send_due()
    models = {c.args[0]: c.args[1] for c in m.send.call_args_list}
    a, b = models["a@x.com"], models["b@x.com"]
    assert "Hi Jane, quick one." in a["briefing_html"] and "Hi Jane, quick one." in a["briefing_text"]
    assert "Hi there, quick one." in b["briefing_html"]  # no name on file
    ed.refresh_from_db()
    assert "{first_name}" in ed.html  # the snapshot keeps the token; each send fills it in
