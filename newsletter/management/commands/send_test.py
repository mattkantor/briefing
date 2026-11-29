from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from newsletter import sending
from newsletter.models import Edition


class Command(BaseCommand):
    help = "Render an edition live from Notion and send it only to TEST_TO. Records the test on the edition."

    def add_arguments(self, parser):
        parser.add_argument("edition", type=int)

    def handle(self, *a, **o):
        e = Edition.objects.filter(pk=o["edition"]).first()
        if not e:
            raise CommandError(f"No edition {o['edition']}")
        try:
            mid = sending.send_test(e)
        except ValueError as ex:
            raise CommandError(f"Edition {e.pk}: {ex}")
        self.stdout.write(f"sent test to {settings.TEST_TO}: {mid}")
