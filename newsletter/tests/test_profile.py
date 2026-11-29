import pytest

from newsletter import notion, profile
from newsletter.models import Client

pytestmark = pytest.mark.django_db


def rt(text, href=None):
    return [{"plain_text": text, "href": href, "text": {"content": text}}]


def blk(id, type, text="", href=None):
    return {"id": id, "type": type, type: {"rich_text": rt(text, href)} if type != "child_database" else {}}


PAGE = [
    blk("h", "heading_2", "Profile"),
    blk("n", "paragraph", "Draft — edit freely. The weekly collection reads this section."),
    blk("b1", "bulleted_list_item", "Industry: refining"),
    {"id": "b2", "type": "bulleted_list_item",
     "bulleted_list_item": {"rich_text": rt("Journals: ") + rt("ogj.com", "http://ogj.com/")}},
    blk("p1", "paragraph", "Related: our post", "https://x.com/post"),
    blk("db", "child_database"),
    blk("after", "paragraph", "not profile"),
]


class FakeNotion:
    def __init__(self, page):
        self.page, self.calls = page, []

    def __call__(self, method, path, **kw):
        self.calls.append((method, path, kw.get("json")))
        return {"results": self.page, "has_more": False} if method == "GET" else {}


def test_to_text_reads_the_section_only():
    assert profile.to_text(PAGE) == "- Industry: refining\n- Journals: ogj.com\nRelated: our post (https://x.com/post)"


def test_to_blocks_round_trips_lines():
    blocks = profile.to_blocks("- Industry: refining\n\nRelated: post")
    assert [b["type"] for b in blocks] == ["paragraph", "bulleted_list_item", "paragraph"]
    assert blocks[0]["paragraph"]["rich_text"][0]["text"]["content"] == profile.NOTE
    assert blocks[1]["bulleted_list_item"]["rich_text"][0]["text"]["content"] == "Industry: refining"


def test_pull_sets_profile(monkeypatch):
    monkeypatch.setattr(notion, "_req", FakeNotion(PAGE))
    c = Client.objects.create(name="B", notion_page_id="pg")
    profile.pull(c)
    c.refresh_from_db()
    assert c.profile.startswith("- Industry: refining")


def test_push_adds_after_heading_then_deletes_old(monkeypatch):
    fake = FakeNotion(PAGE)
    monkeypatch.setattr(notion, "_req", fake)
    profile.push(Client(name="B", notion_page_id="pg", profile="- Industry: chemicals"))
    writes = [(m, p, j) for m, p, j in fake.calls if m != "GET"]
    assert writes[0][0] == "PATCH" and writes[0][1] == "/blocks/pg/children" and writes[0][2]["after"] == "h"
    assert [p for m, p, _ in writes[1:]] == ["/blocks/n", "/blocks/b1", "/blocks/b2", "/blocks/p1"]
    assert all(m == "DELETE" for m, _, _ in writes[1:])


def test_push_without_heading_appends_one(monkeypatch):
    fake = FakeNotion([blk("db", "child_database")])
    monkeypatch.setattr(notion, "_req", fake)
    profile.push(Client(name="B", notion_page_id="pg", profile="x"))
    (m, p, j), = [c for c in fake.calls if c[0] != "GET"]
    assert m == "PATCH" and "after" not in j and j["children"][0]["type"] == "heading_2"


def test_topics_line():
    assert profile.topics("- Industry: x\n- Topics: Rates,  Fraud & Scams , ,Other\n") == ["Rates", "Fraud & Scams"]
    assert profile.topics("- Industry: x") == []


def test_create_page_under_newsbot_with_profile(monkeypatch, settings):
    settings.NOTION_NEWSBOT_PAGE = "nb"
    fake = FakeNotion([])
    fake_post = lambda m, p, **kw: fake(m, p, **kw) or {"id": "new-page"}
    monkeypatch.setattr(notion, "_req", fake_post)
    pid = profile.create_page(Client(name="Gamma", profile="- Industry: x"))
    (m, p, j), = fake.calls
    assert pid == "new-page" and (m, p) == ("POST", "/pages") and j["parent"] == {"page_id": "nb"}
    assert j["properties"]["title"]["title"][0]["text"]["content"] == "Gamma"
    assert [b["type"] for b in j["children"]][:3] == ["heading_2", "paragraph", "bulleted_list_item"]


def test_create_articles_db_has_the_columns(monkeypatch):
    fake = FakeNotion([])
    monkeypatch.setattr(notion, "_req", lambda m, p, **kw: fake(m, p, **kw) or {"id": "new-db"})
    dbid = profile.create_articles_db(Client(name="Gamma", notion_page_id="pg"), ["Rates", "Fraud & Scams"])
    (m, p, j), = fake.calls
    props = j["properties"]
    assert dbid == "new-db" and (m, p) == ("POST", "/databases") and j["parent"] == {"page_id": "pg"}
    assert j["title"][0]["text"]["content"] == "Gamma Articles"
    assert set(props) == {"Title", "Link", "Source", "Summary", "Published", "Category", "Status", "Added"}
    assert [o["name"] for o in props["Category"]["select"]["options"]] == ["Rates", "Fraud & Scams", "Other"]
    assert [o["name"] for o in props["Status"]["select"]["options"]] == ["New", "Reviewed", "Shared"]


def test_add_topics_adds_only_missing(monkeypatch):
    db = {"properties": {"Category": {"select": {"options": [{"name": "Rates", "id": "1", "color": "red"}, {"name": "Other", "id": "2"}]}}}}
    calls = []
    def fake(m, p, **kw):
        calls.append((m, p, kw.get("json")))
        return db
    monkeypatch.setattr(notion, "_req", fake)
    profile.add_topics(Client(articles_db_id="db"), ["Rates", "Lending"])
    assert [c[0] for c in calls] == ["GET", "PATCH"]
    opts = calls[1][2]["properties"]["Category"]["select"]["options"]
    assert [o["name"] for o in opts] == ["Rates", "Other", "Lending"]
    calls.clear()
    profile.add_topics(Client(articles_db_id="db"), ["rates"])  # nothing new: no write
    assert [c[0] for c in calls] == ["GET"]
