from functools import lru_cache

import httpx
from django.conf import settings

BASE = "https://api.postmarkapp.com"


class PostmarkRejected(Exception):
    pass


def _headers():
    return {"X-Postmark-Server-Token": settings.POSTMARK_SERVER_TOKEN, "Accept": "application/json"}


def send_email(to, model):
    """Send one message through the Briefing template; model is its TemplateModel. Returns the MessageID.

    Network/timeout errors and 5xx raise httpx.TransportError (outcome unknown: the Delivery stays
    pending); 4xx and API error codes raise PostmarkRejected (safe to retry).
    """
    r = httpx.post(BASE + "/email/withTemplate", headers=_headers(), timeout=30, json={
        "From": f"{settings.FROM_NAME} <{settings.FROM_EMAIL}>",
        "To": to,
        "TemplateAlias": settings.POSTMARK_TEMPLATE,
        "TemplateModel": model,
        "TrackOpens": True,
        "TrackLinks": "HtmlAndText",
        "MessageStream": "outbound",
    })
    if r.is_server_error:  # Postmark may have accepted it before failing
        raise httpx.TransportError(f"{r.status_code}: {r.text}")
    if not r.is_success:
        raise PostmarkRejected(f"{r.status_code}: {r.text}")
    data = r.json()
    if data.get("ErrorCode", 0) != 0:
        raise PostmarkRejected(f"{data['ErrorCode']}: {data.get('Message', '')}")
    return data["MessageID"]


def send_plain(to, subject, text):
    """One plain-text message (no template, no tracking), e.g. a sign-in link."""
    r = httpx.post(BASE + "/email", headers=_headers(), timeout=30, json={
        "From": f"{settings.FROM_NAME} <{settings.FROM_EMAIL}>", "To": to, "Subject": subject,
        "TextBody": text, "MessageStream": "outbound",
    })
    if not r.is_success or r.json().get("ErrorCode", 0) != 0:
        raise PostmarkRejected(f"{r.status_code}: {r.text}")


def message_events(message_id):
    r = httpx.get(f"{BASE}/messages/outbound/{message_id}/details", headers=_headers(), timeout=30)
    r.raise_for_status()
    return r.json()["MessageEvents"]


@lru_cache(maxsize=1)
def _template():
    # ponytail: cached for the process; a template edit in Postmark shows in the preview after a restart
    r = httpx.get(f"{BASE}/templates/{settings.POSTMARK_TEMPLATE}", headers=_headers(), timeout=30)
    if not r.is_success:
        raise PostmarkRejected(f"{r.status_code}: {r.text}")
    return r.json()


def render_preview(model):
    """The Briefing template rendered with `model`, exactly as Postmark would send it (HTML)."""
    t = _template()
    r = httpx.post(BASE + "/templates/validate", headers=_headers(), timeout=30, json={
        "Subject": t.get("Subject") or "", "HtmlBody": t.get("HtmlBody") or "", "TextBody": t.get("TextBody") or "",
        "LayoutTemplate": t.get("LayoutTemplate"), "TemplateType": t.get("TemplateType") or "Standard",
        "TestRenderModel": model,
    })
    if not r.is_success:
        raise PostmarkRejected(f"{r.status_code}: {r.text}")
    html = r.json().get("HtmlBody") or {}
    if not html.get("ContentIsValid") or html.get("RenderedContent") is None:
        raise PostmarkRejected("; ".join(e.get("Message", "") for e in html.get("ValidationErrors") or []) or "template did not render")
    return html["RenderedContent"]
