import subprocess
from unittest.mock import patch

import pytest
from django.utils import timezone

from newsletter import harness
from newsletter.models import Article, Client, Edition, Recipient, Run

pytestmark = pytest.mark.django_db


@pytest.fixture
def client_():
    c = Client.objects.create(name="Acme", notion_option="Acme")
    Recipient.objects.create(client=c, name="Jane Doe", email="jane@x.com", reader_notes="cares about margins")
    Recipient.objects.create(client=c, name="Off", email="off@x.com", reader_notes="inactive note", active=False)
    Recipient.objects.create(client=c, name="Blank", email="b@x.com", reader_notes="  ")
    Recipient.objects.create(client=c, name="Bob", email="bob@x.com", reader_notes="likes brevity")
    Article.objects.create(client=c, notion_page_id="a1", title="T", notion_status="Reviewed")
    return c


@pytest.fixture
def env():
    done = subprocess.CompletedProcess([], 0, stdout="ok", stderr="")
    with patch("newsletter.harness.subprocess.run", return_value=done) as run, \
         patch("newsletter.harness.sync_articles"), patch("newsletter.harness.sync_all") as sa, \
         patch("newsletter.harness.notion.create_page", return_value={"id": "p1", "url": "https://n/p1"}) as cp, \
         patch("newsletter.harness.notion.update_page") as up, \
         patch("newsletter.harness.notion.get_blocks", return_value=[{"type": "paragraph"}]) as gb:
        yield dict(run=run, sync_all=sa, create=cp, update=up, blocks=gb)


def test_prompt_has_notes_not_identity(client_, env):
    harness.draft_client(client_)
    p = env["run"].call_args.kwargs["input"]
    assert "Reader 1: cares about margins" in p and "Reader 2: likes brevity" in p
    assert "inactive note" not in p
    for s in ("Jane", "jane@x.com", "Bob", "bob@x.com"):
        assert s not in p


def test_no_reviewed_skips(client_, env):
    Article.objects.update(notion_status="New")
    assert harness.draft_client(client_) is None
    assert not Edition.objects.exists()
    env["create"].assert_not_called()
    assert Run.objects.get().output.startswith("skipped")


def test_success_sets_awaiting(client_, env):
    e = harness.draft_client(client_)
    assert e.status == "awaiting_approval" and e.notion_page_id == "p1"
    props = env["create"].call_args.args[1]
    assert props["Title"]["title"][0]["text"]["content"] == f"Newsletter · {timezone.localdate()}"
    assert env["update"].call_args.args[1]["Status"]["select"]["name"] == "Draft"
    env["sync_all"].assert_called_once()


def test_nonzero_exit_fails(client_, env):
    env["run"].return_value = subprocess.CompletedProcess([], 2, stdout="", stderr="boom")
    e = harness.draft_client(client_)
    assert e.status == "draft_failed"
    props = env["update"].call_args.args[1]
    assert props["Status"]["select"]["name"] == "Failed"
    assert "draft failed: exit 2" in props["Send error"]["rich_text"][0]["text"]["content"]


def test_empty_page_fails(client_, env):
    env["blocks"].return_value = []
    e = harness.draft_client(client_)
    assert e.status == "draft_failed"
    assert "empty page" in env["update"].call_args.args[1]["Send error"]["rich_text"][0]["text"]["content"]


def test_never_skips_permissions(client_, env):
    harness.draft_client(client_)
    argv = env["run"].call_args.args[0]
    assert "--dangerously-skip-permissions" not in argv
    assert argv[:2] == ["claude", "-p"] and "--strict-mcp-config" in argv


def test_prompt_portable(client_, env, settings):
    settings.PROJECT_ROOT = "/app"
    harness.draft_client(client_)
    p = env["run"].call_args.kwargs["input"]
    assert "/app" in p and "/Users/" not in p and "AI-Second-Brain" not in p


def test_timeout_and_missing_binary(env):
    env["run"].side_effect = subprocess.TimeoutExpired("claude", 1, output=b"partial")
    r = harness.run_claude("collect", "x")
    assert r.exit_code == -1 and "partial" in r.output and r.finished
    env["run"].side_effect = FileNotFoundError("no claude")
    r = harness.run_claude("collect", "x")
    assert r.exit_code == -1 and "no claude" in r.output and r.finished


def test_collect_syncs(env):
    r = harness.collect()
    assert r.exit_code == 0
    env["sync_all"].assert_called_once()


def test_get_blocks_raising_fails(client_, env):
    env["blocks"].side_effect = RuntimeError("notion down")
    e = harness.draft_client(client_)
    assert e.status == "draft_failed"
    assert "RuntimeError: notion down" in env["update"].call_args.args[1]["Send error"]["rich_text"][0]["text"]["content"]


def test_update_page_raising_on_failure_still_fails(client_, env):
    env["run"].return_value = subprocess.CompletedProcess([], 1, stdout="", stderr="")
    env["update"].side_effect = RuntimeError("nope")
    assert harness.draft_client(client_).status == "draft_failed"
    assert Edition.objects.get().status == "draft_failed"


def test_oserror_finishes_run(env):
    env["run"].side_effect = PermissionError("denied")
    r = harness.run_claude("collect", "x")
    assert r.exit_code == -1 and r.finished and "denied" in r.output
