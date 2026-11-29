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


def message_events(message_id):
    r = httpx.get(f"{BASE}/messages/outbound/{message_id}/details", headers=_headers(), timeout=30)
    r.raise_for_status()
    return r.json()["MessageEvents"]
