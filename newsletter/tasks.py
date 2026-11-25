import logging
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone
from huey import crontab
from huey.contrib.djhuey import db_periodic_task, lock_task

from . import events, harness, sending, sync
from .models import Client, Run

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 3


def _anchor(now, weekday):
    """Most recent weekday (Mon=0) 08:00 Toronto time at or before now."""
    local = timezone.localtime(now)
    anchor = local.replace(hour=8, minute=0, second=0, microsecond=0)
    anchor -= timedelta(days=(local.weekday() - weekday) % 7)
    if anchor > local:
        anchor -= timedelta(days=7)
    return anchor


def _due(runs, anchor, success):
    since = runs.filter(finished__gte=anchor)
    return not since.filter(success).exists() and since.count() < MAX_ATTEMPTS


def collect_due(now=None):
    runs = Run.objects.filter(kind="collect")
    return _due(runs, _anchor(now or timezone.now(), 0), Q(exit_code=0))


def draft_due(client, now=None):
    runs = Run.objects.filter(kind="draft", client=client)
    ok = Q(exit_code=0) | Q(output__startswith="skipped")
    return _due(runs, _anchor(now or timezone.now(), 4), ok)


@db_periodic_task(crontab(minute="0"))
@lock_task("collect")
def collect_task():
    if collect_due():
        harness.collect()


@db_periodic_task(crontab(minute="0"))
@lock_task("draft")
def draft_task():
    for client in Client.objects.filter(active=True):
        try:
            if draft_due(client):
                harness.draft_client(client)
        except Exception:
            logger.exception("draft failed for client %s (%s)", client.pk, client.name)


@db_periodic_task(crontab(minute="*/15"))
@lock_task("sync")
def sync_task():
    sync.sync_all()


@db_periodic_task(crontab(minute="*/5"))
@lock_task("send")
def send_task():
    sending.send_due()


@db_periodic_task(crontab(minute="30"))
@lock_task("events")
def events_task():
    events.fetch_events()
