import httpx
from django.conf import settings

BASE = "https://api.notion.com/v1"


def _req(method, path, **kw):
    r = httpx.request(
        method,
        BASE + path,
        headers={"Authorization": f"Bearer {settings.NOTION_TOKEN}", "Notion-Version": "2022-06-28"},
        timeout=30,
        **kw,
    )
    r.raise_for_status()
    return r.json()


def query_database(db_id, filter=None):
    results, cursor = [], None
    while True:
        body = {}
        if filter:
            body["filter"] = filter
        if cursor:
            body["start_cursor"] = cursor
        data = _req("POST", f"/databases/{db_id}/query", json=body)
        results += data["results"]
        if not data.get("has_more"):
            return results
        cursor = data["next_cursor"]


def update_page(page_id, properties):
    return _req("PATCH", f"/pages/{page_id}", json={"properties": properties})


def select_prop(s):
    return {"select": {"name": s}}


def plain(prop):
    items = (prop or {}).get("title") or (prop or {}).get("rich_text") or []
    return "".join(i.get("plain_text", "") for i in items)
