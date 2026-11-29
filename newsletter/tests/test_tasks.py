from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from newsletter import tasks
from newsletter.models import Client, Run

pytestmark = pytest.mark.django_db
TZ = ZoneInfo("America/Toronto")


def at(day, h, m=0):
    """Nov 2026: day 23 is a Monday, 27 the Friday before the Dec 1 (first Tuesday) send."""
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
        run("draft", at(27, h, 5), exit_code=1, client=c)
    assert not tasks.draft_due(c, at(27, 11))


def test_draft_due_per_client():
    a, b = Client.objects.create(name="A"), Client.objects.create(name="B")
    run("draft", at(27, 8, 5), client=a)
    assert [tasks.draft_due(c, at(27, 9)) for c in (a, b)] == [False, True]


def test_draft_skipped_counts_as_success():
    c = Client.objects.create(name="C")
    run("draft", at(27, 8, 5), exit_code=None, client=c, output="skipped: no Reviewed articles")
    assert not tasks.draft_due(c, at(27, 9))


def test_draft_only_on_friday_before_monthly_send():
    c = Client.objects.create(name="C")  # first Tuesday, 09:00
    assert tasks.draft_anchor(c, at(10, 12)) == at(27, 8)
    assert not tasks.draft_due(c, at(20, 9))  # an ordinary Friday
    assert not tasks.draft_due(c, at(27, 7))  # before 08:00
    assert tasks.draft_due(c, at(27, 8))
    assert tasks.draft_due(c, at(30, 12))  # catch-up through Monday
    assert not tasks.draft_due(c, datetime(2026, 12, 4, 9, tzinfo=TZ))  # after the send: next is Jan


def test_before_anchor_uses_previous_week():
    # Mon 07:00 anchors to the previous Monday, which a success then satisfies
    run("collect", at(16, 8, 5))
    assert not tasks.collect_due(at(23, 7))


def test_dst_week_anchor():
    # fall-back was Sun 2026-11-01; Mon 09:00 EST anchors to Mon 08:00 EST
    a = tasks._anchor(datetime(2026, 11, 2, 9, tzinfo=TZ), 0)
    assert (a.day, a.hour, a.utcoffset()) == (2, 8, timedelta(hours=-5))
    run("collect", at(2, 8, 5))
    assert not tasks.collect_due(datetime(2026, 11, 2, 9, tzinfo=TZ))


def test_inactive_client_not_drafted(monkeypatch):
    Client.objects.create(name="Off", active=False)
    on = Client.objects.create(name="On")
    seen = []
    monkeypatch.setattr(tasks.harness, "draft_client", seen.append)
    monkeypatch.setattr(tasks, "draft_due", lambda c, now=None: True)
    tasks.draft_task.call_local()
    assert seen == [on]


def test_draft_exception_recorded_and_capped(monkeypatch):
    c = Client.objects.create(name="C")

    def boom(client):
        raise RuntimeError("notion down")

    monkeypatch.setattr(tasks.harness, "draft_client", boom)
    monkeypatch.setattr(tasks, "draft_anchor", lambda client, now: at(1, 0))  # anchor before the runs
    for _ in range(3):
        assert tasks.draft_due(c)
        tasks.draft_task.call_local()
    assert Run.objects.filter(kind="draft", client=c, exit_code=-1).count() == 3
    assert not tasks.draft_due(c)


def test_collect_exception_recorded(monkeypatch):
    def boom():
        raise RuntimeError("x")

    monkeypatch.setattr(tasks.harness, "collect", boom)
    monkeypatch.setattr(tasks, "collect_due", lambda now=None: True)
    with pytest.raises(RuntimeError):
        tasks.collect_task.call_local()
    assert Run.objects.filter(kind="collect", exit_code=-1).count() == 1


def test_locked_is_quiet(monkeypatch):
    from huey.exceptions import TaskLockedException

    def locked():
        raise TaskLockedException("held")

    monkeypatch.setattr(tasks.events, "fetch_events", locked)
    tasks.events_task.call_local()  # must not raise


def test_draft_not_due_when_drafted_early():
    from newsletter.models import Edition
    c = Client.objects.create(name="C")
    e = Edition.objects.create(client=c, send_at=datetime(2026, 12, 1, 9, tzinfo=TZ), status="awaiting_approval")
    assert not tasks.draft_due(c, at(27, 9))
    Edition.objects.filter(pk=e.pk).update(status="planning")  # reset: Friday drafts it again
    assert tasks.draft_due(c, at(27, 9))


def test_one_client_collect_is_not_the_weekly_run():
    c = Client.objects.create(name="New")
    run("collect", at(23, 8, 5), client=c)
    assert tasks.collect_due(at(23, 9))
