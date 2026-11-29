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
