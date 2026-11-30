import subprocess
from unittest.mock import patch

import pytest
from django.utils import timezone

from newsletter import harness
from newsletter.models import Article, Client, Edition, Recipient, Run

pytestmark = pytest.mark.django_db


@pytest.fixture
def client_():
    c = Client.objects.create(name="Acme")
    Recipient.objects.create(client=c, name="Jane Doe", email="jane@x.com", reader_notes="cares about margins")
    Recipient.objects.create(client=c, name="Off", email="off@x.com", reader_notes="inactive note", active=False)
    Recipient.objects.create(client=c, name="Blank", email="b@x.com", reader_notes="  ")
    Recipient.objects.create(client=c, name="Bob", email="bob@x.com", reader_notes="likes brevity")
    Article.objects.create(client=c, notion_page_id="a1", title="T", notion_status="Reviewed")
    return c


@pytest.fixture
def env(settings, tmp_path):
    settings.PROJECT_ROOT = tmp_path
    with patch("newsletter.harness.subprocess.run", side_effect=writes()) as run, \
         patch("newsletter.harness.sync_articles"), patch("newsletter.harness.sync_all") as sa, \
         patch("newsletter.notion.update_page") as up:
        yield dict(run=run, sync_all=sa, update=up)


def rt(s):
    return {"rich_text": [{"plain_text": s}]}


def para(s):
    return {"type": "paragraph", "paragraph": {"rich_text": [{"plain_text": s}]}}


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
    other = Client.objects.create(name="Other")
    Article.objects.create(client=other, notion_page_id="s3", title="Other client story", notion_status="Shared")
    harness.draft_client(client_)
    p = env["run"].call_args.kwargs["input"]
    assert "- Old story (https://x/old)" in p
    assert "Gone" not in p and "Other client story" not in p


def test_no_reviewed_skips(client_, env):
    Article.objects.update(notion_status="New")
    assert harness.draft_client(client_) is None
    assert not Edition.objects.exists()
    assert Run.objects.get().output.startswith("skipped")


def test_success_sets_awaiting(client_, env):
    e = harness.draft_client(client_)
    assert e.status == "awaiting_approval" and e.title.startswith("Newsletter · ")
    env["update"].assert_not_called()


def test_nonzero_exit_fails(client_, env):
    env["run"].side_effect = None
    env["run"].return_value = subprocess.CompletedProcess([], 2, stdout="", stderr="boom")
    e = harness.draft_client(client_)
    assert e.status == "draft_failed" and e.send_error == "draft failed: exit 2"


def test_never_skips_permissions(client_, env):
    harness.draft_client(client_)
    argv = env["run"].call_args.args[0]
    assert "--dangerously-skip-permissions" not in argv
    assert argv[:2] == ["claude", "-p"] and "--strict-mcp-config" in argv
    assert "--no-session-persistence" in argv  # else Codex imports the transcript (prompts hold reader notes)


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






def test_theme_articles_window(client_):
    from datetime import date
    Article.objects.create(client=client_, notion_page_id="n1", title="Fresh", notion_status="New", published=date(2026, 11, 20))
    Article.objects.create(client=client_, notion_page_id="n2", title="Stale", notion_status="New", published=date(2026, 9, 1))
    Article.objects.create(client=client_, notion_page_id="n3", title="Undated", notion_status="New")
    Article.objects.create(client=client_, notion_page_id="s1", title="Used", notion_status="Shared", published=date(2026, 11, 20))
    out = harness.theme_articles(client_, today=date(2026, 11, 28))
    assert "Fresh" in out and "[Reviewed] no date" in out  # Reviewed rows count whatever their date
    assert "Stale" not in out and "Undated" not in out and "Used" not in out


def test_no_articles_no_theme_run(env, settings):
    c = Client.objects.create(name="Empty")
    assert harness.suggest_themes(c) is None
    env["run"].assert_not_called()


def test_collect_leaves_themes_to_the_impact_review(client_, env):
    harness.collect()
    assert env["run"].call_count == 1


def test_themes_and_draft_get_the_impact_notes(client_, env):
    Article.objects.filter(pk=client_.article_set.get().pk).update(link="https://x/t", impact="Value: High - big\nImpact: Saves.")
    assert "For Acme: Value: High - big Impact: Saves." in harness.theme_articles(client_)
    harness.draft_client(client_)
    assert "- T (https://x/t): Value: High - big Impact: Saves." in env["run"].call_args.kwargs["input"]


def test_themes_refresh_once_every_article_is_read(client_, env):
    from datetime import date
    Article.objects.create(client=client_, notion_page_id="i1", title="X", link="https://x/x", notion_status="Reviewed")
    env["run"].side_effect = None
    env["run"].return_value = subprocess.CompletedProcess([], 0, stdout="Value: Low - meh", stderr="")
    with patch("newsletter.harness.planning_edition", side_effect=RuntimeError("boom")):
        harness.review_articles(client_)  # a theme failure doesn't break the review
    kinds = list(Run.objects.order_by("id").values_list("kind", flat=True))
    assert kinds == ["impact"]  # themes crashed before its run; the review still saved
    assert Article.objects.get(notion_page_id="i1").impact == "Value: Low - meh"
    harness.review_articles(client_, limit=1)
    assert Run.objects.count() == 1  # nothing new read: no theme refresh


def test_prompt_never_rescans_user_text(settings):
    p = harness._prompt("draft.md", client="Acme", theme="{reader_notes}", reader_notes="SECRET")
    assert "{reader_notes}" in p and p.count("SECRET") == 1




def test_planning_skips_send_already_drafted(client_, env):
    e = harness.draft_client(client_)  # this month's issue, now awaiting approval
    p = harness.planning_edition(client_)
    assert p.pk != e.pk and p.send_at > e.send_at and p.status == "planning"








# --- editions in Django: the draft writes files, Django builds the body ---

import json  # noqa: E402
import re as _re  # noqa: E402
from pathlib import Path  # noqa: E402


def writes(html="<p>Opening <a href=\"https://a/1\">story</a>.</p>", meta=None, raw_json=None):
    """A fake claude run that writes letter.html / letter.json into the run folder named in the prompt."""
    def run(argv, input, **kw):
        from django.conf import settings
        folder = Path(settings.PROJECT_ROOT) / _re.search(r"Run folder: (\S+)", input)[1]
        if html is not None:
            (folder / "letter.html").write_text(html)
        if raw_json is not None or meta is not False:
            (folder / "letter.json").write_text(raw_json if raw_json is not None else json.dumps(meta or {"subject": "Subj", "preview": "Pv"}))
        return subprocess.CompletedProcess([], 0, stdout="drafted", stderr="")
    return run


@pytest.fixture
def droot(settings, tmp_path):
    settings.PROJECT_ROOT = tmp_path
    return tmp_path


def test_draft_reads_files_and_builds_body(client_, env, droot):
    e = harness.planning_edition(client_)
    Edition.objects.filter(pk=e.pk).update(intro="Hi all.\n\nSecond.", signoff="Talk soon,\nMatt", theme="Margins")
    env["run"].side_effect = writes(html='<p>Opening.</p><script>x</script>')
    e = harness.draft_client(client_)
    assert e.status == "awaiting_approval" and (e.subject, e.preview_text) == ("Subj", "Pv")
    assert e.body == "<p>Hi all.</p><p>Second.</p><p>Opening.</p><p>Talk soon,<br>Matt</p>"
    prompt = env["run"].call_args.kwargs["input"]
    assert "Margins" in prompt and "Hi all." in prompt and "Talk soon" in prompt
    assert not list((droot / "data" / "tmp").iterdir())  # run folder removed after reading
    env["update"].assert_not_called()  # no Notion writes for editions


@pytest.mark.parametrize("kw,why", [
    (dict(html=None), "letter.html"), (dict(meta=False), "letter.json"),
    (dict(raw_json="{nope"), "letter.json"), (dict(meta={"subject": "", "preview": "p"}), "Subject"),
    (dict(html="<script>x</script>"), "empty"),
])
def test_draft_missing_files_fails(client_, env, droot, kw, why):
    e = harness.planning_edition(client_)
    Edition.objects.filter(pk=e.pk).update(body="<p>mine</p>")
    env["run"].side_effect = writes(**kw)
    e = harness.draft_client(client_)
    assert e.status == "draft_failed" and why in e.send_error
    assert e.body == "<p>mine</p>"  # untouched


def test_edition_for_no_roll_forward(client_, env):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    old = Edition.objects.create(client=client_, send_at=datetime(2026, 1, 6, 9, tzinfo=ZoneInfo("America/Toronto")), status="planning", theme="Jan")
    e = harness.planning_edition(client_)
    assert e.pk != old.pk and e.send_at > timezone.now()
    assert Edition.objects.get(pk=old.pk).send_at.month == 1  # stays in its month


def test_edition_for_reuses_failed(client_, env):
    e = harness.planning_edition(client_)
    Edition.objects.filter(pk=e.pk).update(status="draft_failed", theme="T")
    again = harness.planning_edition(client_)
    assert again.pk == e.pk and again.status == "planning" and again.theme == "T"


def test_themes_saved_on_edition(client_, env, droot):
    env["run"].side_effect = None
    env["run"].return_value = subprocess.CompletedProcess([], 0, stdout="Theme: margins", stderr="")
    harness.suggest_themes(client_)
    assert harness.planning_edition(client_).theme_ideas == "Theme: margins"
    env["update"].assert_not_called()


def test_tmp_dir_per_run(env, droot):
    a, b = harness.run_claude("collect", "Run folder: {tmp}"), harness.run_claude("collect", "Run folder: {tmp}")
    pa, pb = (env["run"].call_args_list[i].kwargs["input"].split(": ")[1] for i in (0, 1))
    assert pa != pb and pa == f"data/tmp/{a.pk}" and pb == f"data/tmp/{b.pk}"
    assert not (droot / pa).exists()  # collect's folder removed when the run ends


def test_draft_given_planning_edition(client_, env):
    from datetime import timedelta
    e = Edition.objects.create(client=client_, send_at=timezone.now() + timedelta(days=3), status="planning", theme="Given")
    out = harness.draft_client(client_, e)
    assert out.pk == e.pk and out.status == "awaiting_approval"
    assert "Given" in env["run"].call_args.kwargs["input"]


def test_draft_failed_edition_retried_in_place(client_, env):
    e = harness.planning_edition(client_)
    Edition.objects.filter(pk=e.pk).update(status="draft_failed", send_error="x")
    out = harness.draft_client(client_, Edition.objects.get(pk=e.pk))
    assert out.pk == e.pk and out.status == "awaiting_approval" and out.send_error == ""


def test_planning_skips_deleted_edition(client_, env):
    old = harness.planning_edition(client_)
    Edition.objects.filter(pk=old.pk).update(missing_in_notion=True)
    assert harness.planning_edition(client_).pk != old.pk


# --- final review fixes ---

@pytest.mark.parametrize("kw", [dict(raw_json='["x"]'), dict(raw_json='"text"')])
def test_draft_non_object_json_fails(client_, env, droot, kw):
    e = harness.planning_edition(client_)
    env["run"].side_effect = writes(**kw)
    e = harness.draft_client(client_)
    assert e.status == "draft_failed" and "letter.json" in e.send_error


def test_draft_unexpected_error_does_not_stick(client_, env, droot):
    harness.planning_edition(client_)
    with patch("newsletter.harness._read_letter", side_effect=RuntimeError("boom")):
        e = harness.draft_client(client_)
    assert e.status == "draft_failed" and "boom" in e.send_error


def test_explicit_edition_not_open_is_not_redirected(client_, env):
    e = harness.planning_edition(client_)
    Edition.objects.filter(pk=e.pk).update(status="awaiting_approval", body="<p>by hand</p>")
    assert harness.draft_client(client_, Edition.objects.get(pk=e.pk)) is None
    env["run"].assert_not_called()
    assert Edition.objects.count() == 1  # nothing drafted for another month


# --- profile research ---

def test_research_profile_saves_suggestion_with_web_tools_only(client_, env):
    env["run"].side_effect = None
    env["run"].return_value = subprocess.CompletedProcess([], 0, stdout="- Industry: widgets\n", stderr="")
    run = harness.research_profile(client_, "acme.com, sells to banks")
    client_.refresh_from_db()
    argv, prompt = env["run"].call_args.args[0], env["run"].call_args.kwargs["input"]
    assert run.kind == "profile" and client_.profile_suggestion == "- Industry: widgets"
    assert argv[argv.index("--allowedTools") + 1] == "WebSearch,WebFetch"
    assert "acme.com, sells to banks" in prompt and "Acme" in prompt


def test_research_profile_failure_keeps_old_suggestion(client_, env):
    Client.objects.filter(pk=client_.pk).update(profile_suggestion="old")
    env["run"].side_effect = None
    env["run"].return_value = subprocess.CompletedProcess([], 1, stdout="", stderr="boom")
    run = harness.research_profile(client_, "")
    client_.refresh_from_db()
    assert run.exit_code == 1 and client_.profile_suggestion == "old"


def test_collect_one_client(client_, env):
    r = harness.collect(client_)
    p = env["run"].call_args.kwargs["input"]
    assert r.client == client_ and "Process only client Acme" in p and "every client" not in p
    env["sync_all"].assert_not_called()


def test_collect_all_says_every_client(env):
    harness.collect()
    assert "Process every client" in env["run"].call_args_list[0].kwargs["input"]


# --- impact review ---

def test_review_articles_reads_each_with_webfetch_only(client_, env):
    Client.objects.filter(pk=client_.pk).update(profile="- Industry: widgets")
    client_.refresh_from_db()
    a = Article.objects.create(client=client_, notion_page_id="i1", title="Big news", link="https://x/big",
                               notion_status="New", published=timezone.localdate())
    Article.objects.create(client=client_, notion_page_id="i2", title="Used", link="https://x/u", notion_status="Shared")
    Article.objects.create(client=client_, notion_page_id="i3", title="Stale", link="https://x/s", notion_status="New",
                           published=timezone.localdate() - timezone.timedelta(days=90))
    env["run"].side_effect = None
    env["run"].return_value = subprocess.CompletedProcess([], 0, stdout="Value: High - cuts cost\n", stderr="")
    harness.review_articles(client_)
    impact = lambda: Run.objects.filter(kind="impact").count()
    assert impact() == 1  # fixture's "T" has no link; Shared and stale rows skipped
    assert Run.objects.filter(kind="themes").count() == 1  # all read: theme ideas refreshed
    argv, prompt = env["run"].call_args_list[0].args[0], env["run"].call_args_list[0].kwargs["input"]
    assert argv[argv.index("--allowedTools") + 1] == "WebFetch"
    assert "https://x/big" in prompt and "Industry: widgets" in prompt and "Acme" in prompt
    a.refresh_from_db()
    assert a.impact == "Value: High - cuts cost" and a.impact_tries == 1
    harness.review_articles(client_)
    assert impact() == 1 and Run.objects.filter(kind="themes").count() == 1  # done once, never again


def test_review_articles_gives_up_after_three_failures(client_, env):
    a = Article.objects.create(client=client_, notion_page_id="i1", title="X", link="https://x/x", notion_status="Reviewed")
    env["run"].side_effect = None
    env["run"].return_value = subprocess.CompletedProcess([], 1, stdout="", stderr="boom")
    for _ in range(5):
        harness.review_articles(client_)
    a.refresh_from_db()
    assert Run.objects.filter(kind="impact").count() == 3 and a.impact == ""
