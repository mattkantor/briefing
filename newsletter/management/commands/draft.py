from django.core.management.base import BaseCommand, CommandError

from newsletter import harness
from newsletter.models import Client


class Command(BaseCommand):
    help = "Draft a letter for one client (exact client name)."

    def add_arguments(self, parser):
        parser.add_argument("client")

    def handle(self, *a, **o):
        c = Client.objects.filter(name=o["client"]).first()
        if not c:
            raise CommandError(f"No client named {o['client']!r}")
        e = harness.draft_client(c)
        self.stdout.write(f"draft: {e.status} (edition {e.pk})" if e else "draft: skipped (no Reviewed articles)")
