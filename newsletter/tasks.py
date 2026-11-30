import logging
import os
import subprocess
from functools import wraps
from datetime import datetime, time, timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone
from huey import crontab
from huey.exceptions import TaskLockedException
from huey.contrib.djhuey import HUEY, db_periodic_task, db_task, lock_task

from . import events, harness, sending, sync
from .models import Client, Edition, Run, next_send_at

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
    runs = Run.objects.filter(kind="collect", client__isnull=True)  # one-client runs are extra
    return _due(runs, _anchor(now or timezone.now(), 0), Q(exit_code=0))


def draft_anchor(client, now):
    """08:00 on the Friday before the client's next monthly send."""
    send = timezone.localtime(next_send_at(client, now))
    back = (send.weekday() - 4) % 7 or 7
    return datetime.combine(send.date() - timedelta(days=back), time(8), tzinfo=send.tzinfo)


def draft_due(client, now=None):
    now = now or timezone.now()
    anchor = draft_anchor(client, now)
    if now < anchor:
        return False
    # drafted early with Draft now: without this the Friday run would move on and draft next month
    if Edition.objects.filter(client=client, send_at=next_send_at(client, now)).exclude(
            status__in=("planning", "draft_failed")).exists():
        return False
    runs = Run.objects.filter(kind="draft", client=client)
    ok = Q(exit_code=0) | Q(output__startswith="skipped")
    return _due(runs, anchor, ok)


def _failed(kind, e, client=None):
    # a crash before the harness wrote its own Run must still count toward the attempt cap
    Run.objects.create(kind=kind, client=client, finished=timezone.now(), exit_code=-1,
                       output=f"{kind}_task exception: {type(e).__name__}")


def _quiet_if_locked(fn):
    @wraps(fn)
    def wrapper():
        try:
            return fn()
        except TaskLockedException:
            logger.info("%s skipped: previous run still holds the lock", fn.__name__)
    return wrapper


@db_periodic_task(crontab(minute="0"))
@_quiet_if_locked
@lock_task("collect")
def collect_task():
    if collect_due():
        try:
            harness.collect()
        except Exception as e:
            _failed("collect", e)
            raise


@db_periodic_task(crontab(minute="0"))
@_quiet_if_locked
@lock_task("draft")
def draft_task():
    for client in Client.objects.filter(active=True):
        try:
            if draft_due(client):
                harness.draft_client(client)
        except Exception as e:
            logger.exception("draft failed for client %s (%s)", client.pk, client.name)
            _failed("draft", e, client)


@db_task()
@lock_task("draft")
def draft_edition_task(edition_id):
    """Draft now / Redraft from the dashboard. If a draft is already running this one is dropped (TaskLockedException)."""
    e = Edition.objects.select_related("client").get(pk=edition_id)
    try:
        harness.draft_client(e.client, e)
    except Exception as ex:
        logger.exception("draft now failed for edition %s", e.pk)
        _failed("draft", ex, e.client)


@db_task()
def collect_client_task(client_id):
    """Collect articles now, for one client. Shares the weekly collect's lock: both write the same databases."""
    c = Client.objects.get(pk=client_id)
    try:
        with HUEY.lock_task("collect"):
            harness.collect(c)
    except TaskLockedException:
        Run.objects.create(kind="collect", client=c, finished=timezone.now(), exit_code=-1,
                           output="skipped: another collect was running; try again when it finishes")
    except Exception as ex:
        logger.exception("collect failed for client %s", c.pk)
        _failed("collect", ex, c)


@db_task()
@lock_task("profile")
def research_profile_task(client_id, notes):
    c = Client.objects.get(pk=client_id)
    try:
        harness.research_profile(c, notes)
    except Exception as ex:
        logger.exception("profile research failed for client %s", c.pk)
        _failed("profile", ex, c)


@db_periodic_task(crontab(minute="*/15"))
@_quiet_if_locked
@lock_task("sync")
def sync_task():
    sync.sync_all()


@db_periodic_task(crontab(minute="7,22,37,52"))  # just after each sync
@_quiet_if_locked
@lock_task("impact")
def impact_task():
    for c in Client.objects.filter(active=True):
        try:
            harness.review_articles(c)
        except Exception:
            logger.exception("impact review failed for client %s (%s)", c.pk, c.name)


@db_periodic_task(crontab(minute="*/5"))
@_quiet_if_locked
@lock_task("send")
def send_task():
    sending.send_due()


@db_periodic_task(crontab(minute="30"))
@_quiet_if_locked
@lock_task("events")
def events_task():
    events.fetch_events()


# Huey crontabs run in UTC: 07:00 UTC is 03:00 Toronto in summer, 02:00 in winter.
@db_periodic_task(crontab(hour="7", minute="0"))
@_quiet_if_locked
@lock_task("backup")
def backup_task():
    script = settings.PROJECT_ROOT / "deploy/backup.sh"
    subprocess.run(["sh", str(script)], check=True, env={**os.environ, "DATA_DIR": str(settings.DATA_DIR)})
