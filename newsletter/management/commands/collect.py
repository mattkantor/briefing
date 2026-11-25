from django.core.management.base import BaseCommand

from newsletter import harness


class Command(BaseCommand):
    help = "Collect articles for all clients through Claude Code, then sync."

    def handle(self, *a, **o):
        r = harness.collect()
        self.stdout.write(f"collect: exit {r.exit_code}")
