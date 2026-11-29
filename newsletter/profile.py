"""The client Profile: edited in the app, copied one way to the client's Notion page, where the collect
skill and the Grok bot read it. The section is the blocks between the "Profile" heading and the next block
that isn't a paragraph or bullet (the articles database). Lines starting "- " are bullets."""
from django.conf import settings

from newsletter import notion

NOTE = "Edited in the newsletter app. Changes made here are overwritten."
TEXT_TYPES = ("paragraph", "bulleted_list_item")


def _children(page_id):
    # ponytail: first 100 blocks only; the Profile sits at the top of the page
    return notion._req("GET", f"/blocks/{page_id}/children?page_size=100")["results"]


def _text(block):
    out = []
    for r in block[block["type"]].get("rich_text", []):
        t, href = r["plain_text"], r.get("href")
        out.append(f"{t} ({href})" if href and href.rstrip("/") not in (f"http://{t}", f"https://{t}") else t)
    return "".join(out)


def _section(blocks):
    """(heading block or None, the section's blocks)"""
    for i, b in enumerate(blocks):
        if b["type"].startswith("heading") and _text(b).strip() == "Profile":
            rest = []
            for s in blocks[i + 1:]:
                if s["type"] not in TEXT_TYPES:
                    break
                rest.append(s)
            return b, rest
    return None, []


def to_text(blocks):
    _, section = _section(blocks)
    lines = []
    for b in section:
        t = _text(b)
        if t == NOTE or t.startswith("Draft — edit freely"):
            continue
        lines.append(f"- {t}" if b["type"] == "bulleted_list_item" else t)
    return "\n".join(lines)


def _block(type, text):
    chunks = [text[i:i + 2000] for i in range(0, len(text), 2000)] or [""]  # Notion's limit per text item
    return {"object": "block", "type": type, type: {"rich_text": [{"type": "text", "text": {"content": c}} for c in chunks]}}


def to_blocks(text):
    blocks = [_block("paragraph", NOTE)]
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("- "):
            blocks.append(_block("bulleted_list_item", line[2:].strip()))
        elif line:
            blocks.append(_block("paragraph", line))
    return blocks


def pull(client):
    client.profile = to_text(_children(client.notion_page_id))
    client.save(update_fields=["profile"])


def push(client):
    """Replace the page's Profile section with client.profile. Adds the new blocks before deleting the old,
    so a failure part-way leaves extra lines in Notion, never none."""
    page = client.notion_page_id
    heading, old = _section(_children(page))
    new = to_blocks(client.profile)
    if heading is None:
        # ponytail: the API can't insert at the top of a page, so a new Profile goes at the end
        notion._req("PATCH", f"/blocks/{page}/children", json={"children": [_block("heading_2", "Profile"), *new]})
        return
    notion._req("PATCH", f"/blocks/{page}/children", json={"children": new, "after": heading["id"]})
    for b in old:
        notion._req("DELETE", f"/blocks/{b['id']}")


# --- a new client's Notion page and articles database ---

def topics(text):
    """The "- Topics: a, b" line: the Category options of the client's articles database ("Other" is always added)."""
    for line in text.splitlines():
        key, _, value = line.strip().lstrip("- ").partition(":")
        if key.strip().lower() == "topics":
            return [t.strip()[:100] for t in value.split(",") if t.strip() and t.strip().lower() != "other"]
    return []


def _title(text):
    return [{"type": "text", "text": {"content": text}}]


def create_page(client):
    """The client's page under NewsBot, with its Profile section. Returns the page id."""
    page = notion._req("POST", "/pages", json={
        "parent": {"page_id": settings.NOTION_NEWSBOT_PAGE},
        "properties": {"title": {"title": _title(client.name)}},
        "children": [_block("heading_2", "Profile"), *to_blocks(client.profile)],
    })
    return page["id"]


def create_articles_db(client, topics):
    """The articles database on the client's page, with the same columns as the others. Returns its id."""
    opts = lambda names: {"select": {"options": [{"name": n} for n in names]}}
    db = notion._req("POST", "/databases", json={
        "parent": {"page_id": client.notion_page_id},
        "title": _title(f"{client.name} Articles"),
        "properties": {
            "Title": {"title": {}}, "Link": {"url": {}}, "Source": {"rich_text": {}}, "Summary": {"rich_text": {}},
            "Published": {"date": {}}, "Category": opts([*topics, "Other"]),
            "Status": opts(["New", "Reviewed", "Shared"]), "Added": {"created_time": {}},
        },
    })
    return db["id"]


def add_topics(client, topics):
    """New topics become Category options; nothing is removed (remove options in Notion)."""
    db = notion._req("GET", f"/databases/{client.articles_db_id}")
    have = db["properties"]["Category"]["select"]["options"]
    names = {o["name"].lower() for o in have}
    new = [{"name": t} for t in topics if t.lower() not in names]
    if new:
        notion._req("PATCH", f"/databases/{client.articles_db_id}",
                    json={"properties": {"Category": {"select": {"options": [*have, *new]}}}})
