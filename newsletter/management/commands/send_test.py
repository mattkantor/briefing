from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from newsletter import notion, postmark, render
from newsletter.models import Edition


class Command(BaseCommand):
    help = "Render an edition live from Notion and send it only to TEST_TO. Writes nothing."

    def add_arguments(self, parser):
        parser.add_argument("edition", type=int)

    def handle(self, *a, **o):
        if not settings.TEST_TO:
            raise CommandError("TEST_TO is not set")
        e = Edition.objects.filter(pk=o["edition"]).first()
        if not e or not e.notion_page_id:
            raise CommandError(f"No edition {o['edition']} with a Notion page")
        subject = notion.plain(notion.get_page(e.notion_page_id)["properties"].get("Subject"))
        html, text = render.render(notion.get_blocks(e.notion_page_id))
        mid = postmark.send_email(settings.TEST_TO, "[TEST] " + subject, html, text)
        self.stdout.write(f"sent test to {settings.TEST_TO}: {mid}")
