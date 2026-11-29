from django.core.management.base import BaseCommand

from newsletter import notion, render
from newsletter.models import Edition


class Command(BaseCommand):
    help = "One-time cutover: copy each edition's Notion row (fields and letter) into Django. Safe to run twice."

    def handle(self, *a, **o):
        for e in Edition.objects.exclude(notion_page_id=None).order_by("pk"):
            page = notion.get_page(e.notion_page_id)
            if page.get("in_trash") or page.get("archived"):
                self.stdout.write(f"{e.pk} {e.client}: skipped (trash)")
                continue
            p = page.get("properties") or {}
            for field, prop in (("theme", "Theme"), ("intro", "Intro"), ("signoff", "Signoff"),
                                ("theme_ideas", "Theme ideas"), ("subject", "Subject"), ("preview_text", "Preview text")):
                setattr(e, field, notion.plain(p.get(prop)).strip())
            blocks = notion.get_blocks(e.notion_page_id)
            if blocks:
                e.body = render.render(blocks)[0]
            e.save()
            self.stdout.write(f"{e.pk} {e.client}: imported ({len(blocks)} blocks)")
