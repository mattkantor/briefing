from unittest.mock import patch

import pytest
from django.core.management import call_command
from django.utils import timezone

from newsletter import render
from newsletter.models import Client, Edition

pytestmark = pytest.mark.django_db


def rt(s):
    return {"rich_text": [{"plain_text": s}]}


def para(s):
    return {"type": "paragraph", "paragraph": {"rich_text": [{"type": "text", "plain_text": s}]}}


PROPS = {"Theme": rt("T"), "Intro": rt("I"), "Signoff": rt("S"), "Theme ideas": rt("Ideas"),
         "Subject": rt("Subj"), "Preview text": rt("Pv")}
BLOCKS = [para("Hi all."), para("Second.")]


@pytest.fixture
def eds():
    c = Client.objects.create(name="C")
    live = Edition.objects.create(client=c, notion_page_id="live", send_at=timezone.now(), status="planning")
    gone = Edition.objects.create(client=c, notion_page_id="gone", send_at=timezone.now(), status="planning", theme="keep")
    return live, gone


def fake_page(pid):
    return {"properties": PROPS, "in_trash": pid == "gone"}


def run():
    with patch("newsletter.management.commands.import_notion_editions.notion.get_page", side_effect=fake_page), \
         patch("newsletter.management.commands.import_notion_editions.notion.get_blocks", return_value=BLOCKS):
        call_command("import_notion_editions")


def test_import_copies_fields_and_body(eds):
    run()
    e = Edition.objects.get(pk=eds[0].pk)
    assert (e.theme, e.intro, e.signoff, e.theme_ideas, e.subject, e.preview_text) == ("T", "I", "S", "Ideas", "Subj", "Pv")
    assert e.body == render.render(BLOCKS)[0] and e.status == "planning"


def test_import_idempotent_skips_trash(eds):
    run()
    run()
    assert Edition.objects.get(pk=eds[1].pk).theme == "keep"
    assert Edition.objects.filter(body__contains="Hi all.").count() == 1
