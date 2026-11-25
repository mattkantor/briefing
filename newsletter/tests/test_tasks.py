from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from newsletter import tasks
from newsletter.models import Client, Run

pytestmark = pytest.mark.django_db
TZ = ZoneInfo("America/Toronto")


def at(day, h, m=0):
    """Nov 2026: day 23 is a Monday, 20 a Friday."""
    return datetime(2026, 11, day, h, m, tzinfo=TZ)


def run(kind, finished, exit_code=0, client=None, output=""):
    return Run.objects.create(kind=kind, client=client, finished=finished, exit_code=exit_code, output=output)


def test_collect_due_monday_morning():
    assert tasks.collect_due(at(23, 8))


def test_collect_not_due_after_success():
    run("collect", at(23, 8, 5))
    assert not tasks.collect_due(at(23, 9))


def test_collect_catch_up():
    run("collect", at(16, 8, 5))
    assert tasks.collect_due(at(25, 10))


def test_collect_not_due_sunday():
    run("collect", at(23, 8, 5))
    assert not tasks.collect_due(at(29, 12))


def test_failed_run_still_due():
    run("collect", at(23, 8, 5), exit_code=1)
    assert tasks.collect_due(at(23, 9))


def test_attempts_capped():
    for h in (8, 9, 10):
        run("collect", at(23, h, 5), exit_code=1)
    assert not tasks.collect_due(at(23, 11))
    c = Client.objects.create(name="C")
    for h in (8, 9, 10):
        run("draft", at(20, h, 5), exit_code=1, client=c)
    assert not tasks.draft_due(c, at(20, 11))


def test_draft_due_per_client():
    a, b = Client.objects.create(name="A"), Client.objects.create(name="B")
    run("draft", at(20, 8, 5), client=a)
    assert [tasks.draft_due(c, at(20, 9)) for c in (a, b)] == [False, True]


def test_draft_skipped_counts_as_success():
    c = Client.objects.create(name="C")
    run("draft", at(20, 8, 5), exit_code=None, client=c, output="skipped: no Reviewed articles")
    assert not tasks.draft_due(c, at(20, 9))


def test_before_anchor_uses_previous_week():
    # Mon 07:00 anchors to the previous Monday, which a success then satisfies
    run("collect", at(16, 8, 5))
    assert not tasks.collect_due(at(23, 7))
