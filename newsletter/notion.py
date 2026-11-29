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


def get_blocks(page_id):
    results, cursor = [], None
    while True:
        params = {"page_size": 100}
        if cursor:
            params["start_cursor"] = cursor
        data = _req("GET", f"/blocks/{page_id}/children", params=params)
        results += data["results"]
        if not data.get("has_more"):
            return results
        cursor = data["next_cursor"]


def get_page(page_id):
    return _req("GET", f"/pages/{page_id}")


def create_page(db_id, properties):
    return _req("POST", "/pages", json={"parent": {"database_id": db_id}, "properties": properties})


def update_page(page_id, properties):
    return _req("PATCH", f"/pages/{page_id}", json={"properties": properties})


def append_blocks(page_id, blocks):
    return _req("PATCH", f"/blocks/{page_id}/children", json={"children": blocks})


def _rich(s):
    # Notion caps one rich-text item at 2000 chars; longer text goes in several items
    return [{"text": {"content": s[i:i + 2000]}} for i in range(0, max(len(s), 1), 2000)]


def paragraph(s):
    return {"object": "block", "type": "paragraph", "paragraph": {"rich_text": _rich(s)}}


def block_text(block):
    return "".join(i.get("plain_text", "") for i in (block.get(block.get("type")) or {}).get("rich_text") or [])


def title_prop(s):
    return {"title": _rich(s)}


def text_prop(s):
    return {"rich_text": _rich(s)}


def select_prop(s):
    return {"select": {"name": s}}


def date_prop(dt):
    return {"date": {"start": dt.isoformat()} if dt else None}


def plain(prop):
    items = (prop or {}).get("title") or (prop or {}).get("rich_text") or []
    return "".join(i.get("plain_text", "") for i in items)


def delete_block(block_id):
    return _req("DELETE", f"/blocks/{block_id}")
