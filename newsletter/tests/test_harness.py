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


def test_prompt_lists_shared_articles(client_, env):
    Article.objects.create(client=client_, notion_page_id="s1", title="Old story", link="https://x/old", notion_status="Shared")
    Article.objects.create(client=client_, notion_page_id="s2", title="Gone", link="https://x/gone", notion_status="Shared", missing_in_notion=True)
    other = Client.objects.create(name="Other", notion_option="Other")
    Article.objects.create(client=other, notion_page_id="s3", title="Other client story", notion_status="Shared")
    harness.draft_client(client_)
    p = env["run"].call_args.kwargs["input"]
    assert "- Old story (https://x/old)" in p
    assert "Gone" not in p and "Other client story" not in p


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
    for name in ("draft.md", "collect.md"):
        p = harness._prompt(name, client="Acme", page_id="p1")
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


def test_env_scoped_to_what_claude_needs(env, monkeypatch):
    monkeypatch.setenv("POSTMARK_SERVER_TOKEN", "pm")
    monkeypatch.setenv("DJANGO_SECRET_KEY", "sk")
    monkeypatch.setenv("NOTION_TOKEN", "nt")
    monkeypatch.delenv("PERPLEXITY_API_KEY", raising=False)
    monkeypatch.setenv("USER", "matt")
    monkeypatch.setenv("TMPDIR", "/tmp/x")
    harness.run_claude("collect", "x")
    e = env["run"].call_args.kwargs["env"]
    assert "POSTMARK_SERVER_TOKEN" not in e and "DJANGO_SECRET_KEY" not in e
    assert e["NOTION_TOKEN"] == "nt" and "PERPLEXITY_API_KEY" not in e and "PATH" in e
    assert e["USER"] == "matt" and e["TMPDIR"] == "/tmp/x"


def test_tool_rules(env, settings, tmp_path):
    settings.PROJECT_ROOT = tmp_path
    harness.run_claude("collect", "x")
    argv = env["run"].call_args.args[0]
    allowed = argv[argv.index("--allowedTools") + 1].split(",")
    denied = argv[argv.index("--disallowedTools") + 1].split(",")
    assert "Read" not in allowed and "Read(./.claude/**)" in allowed
    assert "Edit(./data/tmp/**)" in allowed
    assert "Bash(wc -w:*)" in allowed
    assert {"Read(./.env)", "Read(**/.env)"} <= set(denied)
    assert (tmp_path / "data" / "tmp").is_dir()


def test_collect_prompt_uses_relative_script(env):
    harness.collect()
    p = env["run"].call_args.kwargs["input"]
    assert "python3 .claude/skills/newsletter-collect/perplexity_search.py" in p
    assert "/.claude/skills/newsletter-collect/perplexity_search.py" not in p


def test_tmp_cleared_each_run(env, settings, tmp_path):
    settings.PROJECT_ROOT = tmp_path
    (tmp_path / "data" / "tmp").mkdir(parents=True)
    (tmp_path / "data" / "tmp" / "acme-links.txt").write_text("https://old")
    harness.run_claude("collect", "x")
    assert (tmp_path / "data" / "tmp").is_dir()
    assert list((tmp_path / "data" / "tmp").iterdir()) == []
