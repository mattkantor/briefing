import json
import logging
import os
import re
import shutil
from datetime import timedelta
import subprocess
from pathlib import Path

from django.conf import settings
from django.db import models
from django.utils import timezone
from html import escape

from . import emailhtml
from .models import Article, Client, Edition, Run, next_send_at
from .sync import sync_all, sync_articles

logger = logging.getLogger(__name__)


PLACEHOLDERS = ("project_root", "client", "shared_articles", "reader_notes", "theme", "intro", "signoff", "articles", "notes", "scope", "profile", "article", "article_notes")


def _prompt(name, **v):
    t = (Path(__file__).resolve().parent.parent / "prompts" / name).read_text()
    v["project_root"] = str(settings.PROJECT_ROOT)
    # one pass, so user-entered text (reader notes, theme, intro) is never rescanned for placeholders
    return re.sub(r"\{(\w+)\}", lambda m: v.get(m[1], "") if m[1] in PLACEHOLDERS else m[0], t)


# ponytail: claude gets only these env vars; that, not the tool rules, is what keeps
# POSTMARK_SERVER_TOKEN / DJANGO_SECRET_KEY away from a prompt-injected WebFetch.
CLAUDE_ENV = ("PATH", "HOME", "LANG", "USER", "LOGNAME", "TMPDIR", "SHELL", "ANTHROPIC_API_KEY", "NOTION_TOKEN", "PERPLEXITY_API_KEY", "DISABLE_AUTOUPDATER")


# the draft only reads Notion: Django saves the letter and marks Shared at send time
NOTION_WRITES = {f"mcp__notion__API-{t}" for t in ("patch-block-children", "patch-page", "post-page")}

# profile research only searches and reads the web: no Notion, no files
PROFILE_TOOLS = ("WebSearch", "WebFetch")
# the impact review only opens the article's own page
WEB_ONLY = {"profile": PROFILE_TOOLS, "impact": ("WebFetch",)}


def run_claude(kind, prompt, client=None, keep_tmp=False):
    """Run claude headless. `{tmp}` in the prompt becomes this run's own folder (data/tmp/<run id>),
    so concurrent runs (collect holds a different lock than draft) never clear each other's files.
    The folder is removed when the run ends unless keep_tmp, in which case the caller removes run.tmp."""
    run = Run.objects.create(kind=kind, client=client)
    rel = f"data/tmp/{run.pk}"
    run.tmp = Path(settings.PROJECT_ROOT) / rel
    prompt = prompt.replace("{tmp}", rel)
    argv = [
        "claude", "-p", "--no-session-persistence",  # no transcript on disk for other apps (Codex) to import
        "--mcp-config", str(Path(settings.PROJECT_ROOT) / ".mcp.json"),
        "--strict-mcp-config",
        "--allowedTools", ",".join(WEB_ONLY[kind] if kind in WEB_ONLY else
                                   (t for t in settings.HARNESS_ALLOWED_TOOLS if kind != "draft" or t not in NOTION_WRITES)),
        "--disallowedTools", ",".join(settings.HARNESS_DISALLOWED_TOOLS),
        "--output-format", "text",
    ]
    try:
        # fresh dir per run: Write can't overwrite a file it hasn't Read, and a leftover file would be stale
        run.tmp.mkdir(parents=True, exist_ok=True)
        p = subprocess.run(
            argv, input=prompt, text=True, capture_output=True,
            cwd=settings.PROJECT_ROOT, timeout=settings.HARNESS_TIMEOUT,
            env={k: os.environ[k] for k in CLAUDE_ENV if k in os.environ},
        )
        run.exit_code, run.output = p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired as e:
        out = e.output or b""
        err = e.stderr or b""
        dec = lambda b: b.decode(errors="replace") if isinstance(b, bytes) else (b or "")
        run.exit_code, run.output = -1, dec(out) + dec(err) + "\ntimed out"
    except Exception as e:  # FileNotFoundError (no claude), PermissionError, ...
        run.exit_code, run.output = -1, repr(e)
    finally:
        run.finished = timezone.now()
        run.save()
        if not keep_tmp:
            shutil.rmtree(run.tmp, ignore_errors=True)
    return run


def reader_notes(client):
    notes = [
        r.reader_notes.strip()
        for r in client.recipient_set.filter(active=True).order_by("id")
        if r.reader_notes.strip()
    ]
    return "\n".join(f"Reader {i}: {n}" for i, n in enumerate(notes, 1)) or "(none)"


def shared_articles(client):
    # ponytail: Django's mirror is the do-not-repeat list; Claude's own Notion filter missed Shared rows.
    rows = client.article_set.filter(notion_status="Shared", missing_in_notion=False).order_by("id")
    return "\n".join(f"- {a.title} ({a.link})" for a in rows) or "(none)"


def this_month(client, today=None):
    # ponytail: "this month" = every Reviewed row plus New rows published in the last 35 days;
    # New rows never leave New, so without the date cut they'd pile up forever.
    since = (today or timezone.localdate()) - timedelta(days=35)
    return client.article_set.filter(missing_in_notion=False).filter(
        models.Q(notion_status="Reviewed") | models.Q(notion_status="New", published__gte=since))


def _note(a):
    """The article's impact note on one line, or "" when it hasn't been read yet."""
    return " ".join(line.strip() for line in a.impact.splitlines() if line.strip())


def theme_articles(client, today=None):
    rows = this_month(client, today).order_by("published", "id")
    return "\n".join(
        f"- [{a.notion_status}] {a.published or 'no date'} | {a.source} | {a.category} | {a.title}: {a.summary}"
        + (f"\n  For {client.name}: {_note(a)}" if a.impact else "")
        for a in rows
    )


def article_notes(client):
    """Each Reviewed article's impact note, for the draft: which articles carry the story and what to suggest."""
    rows = client.article_set.filter(notion_status="Reviewed", missing_in_notion=False).exclude(impact="").order_by("id")
    return "\n".join(f"- {a.title} ({a.link}): {_note(a)}" for a in rows) or "(none)"


def _title(send_at):
    return f"Newsletter · {timezone.localtime(send_at):%B %Y}"


def edition_for(client, send_at):
    """The client's open edition for exactly this send: a failed draft is reopened, never rolled to another month."""
    e = (Edition.objects.filter(client=client, send_at=send_at, missing_in_notion=False,
                                status__in=(Edition.Status.PLANNING, Edition.Status.DRAFT_FAILED))
         .order_by("-id").first())
    if e:
        if e.status == Edition.Status.DRAFT_FAILED:
            Edition.objects.filter(pk=e.pk).update(status=Edition.Status.PLANNING)
            e.status = Edition.Status.PLANNING
        return e
    return Edition.objects.create(client=client, title=_title(send_at), send_at=send_at, status=Edition.Status.PLANNING)


def planning_edition(client):
    """The edition for the client's next send that isn't drafted yet."""
    send_at = next_send_at(client, timezone.now())
    # the Monday collect before a Tuesday send: that issue is already drafted, so plan the one after
    open_ = (Edition.Status.PLANNING, Edition.Status.DRAFT_FAILED)
    if Edition.objects.filter(client=client, send_at=send_at, missing_in_notion=False).exclude(status__in=open_).exists():
        send_at = next_send_at(client, send_at)
    return edition_for(client, send_at)


def suggest_themes(client):
    articles = theme_articles(client)
    if not articles:
        return None
    e = planning_edition(client)
    run = run_claude("themes", _prompt("themes.md", client=client.name, articles=articles), client)
    if run.exit_code == 0 and run.output.strip():
        Edition.objects.filter(pk=e.pk).update(theme_ideas=run.output.strip())
    return run


def research_profile(client, notes):
    """Research profile: a web-searched profile, kept as a suggestion until Matt puts it in the box and saves."""
    run = run_claude("profile", _prompt("profile.md", client=client.name, notes=notes.strip() or "(none)"), client)
    if run.exit_code == 0 and run.output.strip():
        Client.objects.filter(pk=client.pk).update(profile_suggestion=run.output.strip())
    return run


IMPACT_TRIES = 3


def review_articles(client, limit=20):
    """Impact: Claude reads each of this month's articles in full and says what it's worth to the client's
    leadership. Covers every writer (collect, the Grok bot, by hand) because it runs on Django's synced copy."""
    pending = this_month(client).filter(impact="", impact_tries__lt=IMPACT_TRIES).exclude(link="")
    rows = list(pending.order_by("-id")[:limit])  # ponytail: newest 20 per pass; the next pass picks up the rest
    for a in rows:
        Article.objects.filter(pk=a.pk).update(impact_tries=models.F("impact_tries") + 1)
        article = f"Title: {a.title}\nSource: {a.source}\nPublished: {a.published or 'no date'}\nLink: {a.link}\nSummary: {a.summary or '(none)'}"
        run = run_claude("impact", _prompt("impact.md", client=client.name, profile=client.profile.strip() or "(none)",
                                           article=article), client)
        if run.exit_code == 0 and run.output.strip().lower().startswith("value:"):  # not "Execution error": that's a retry
            Article.objects.filter(pk=a.pk).update(impact=run.output.strip())
    # theme ideas are built from the notes, so they wait until every new article has one
    if rows and not pending.exists():
        try:
            suggest_themes(client)
        except Exception:
            logger.exception("theme ideas failed for client %s (%s)", client.pk, client.name)


def collect(client=None):
    """The weekly collect for every client, or Collect articles now for one (a new client needn't wait for Monday)."""
    if client:
        scope = (f"Process only client {client.name}: its page under the NewsBot page (41ec10dcabba809084b8e30f7e6d4dde). "
                 "Do not touch any other client.")
    else:
        scope = "Process every client under the NewsBot page (41ec10dcabba809084b8e30f7e6d4dde)."
    run = run_claude("collect", _prompt("collect.md", scope=scope), client)
    if client:
        sync_articles(client)
    else:
        sync_all()
    return run  # impact_task reads the new articles, then refreshes the theme ideas


def _paragraphs(intro):
    return [p.strip() for p in re.split(r"\n\s*\n", intro) if p.strip()]


def _html_paragraphs(text):
    return "".join(f"<p>{escape(p).replace(chr(10), '<br>')}</p>" for p in _paragraphs(text))


def _read_letter(folder):
    """(body html, subject, preview) from the run folder, or raise ValueError naming what's wrong."""
    try:
        html = (folder / "letter.html").read_text()
    except OSError:
        raise ValueError("no letter.html")
    try:
        meta = json.loads((folder / "letter.json").read_text())
    except (OSError, ValueError):
        raise ValueError("no valid letter.json")
    if not isinstance(meta, dict):
        raise ValueError("letter.json is not an object with subject and preview")
    subject, preview = str(meta.get("subject") or "").strip(), str(meta.get("preview") or "").strip()
    if not subject:
        raise ValueError("Subject is empty in letter.json")
    letter = emailhtml.clean(html)
    if not emailhtml.to_text(letter).strip():
        raise ValueError("letter.html is empty")
    return letter, subject, preview


def draft_client(client, edition=None):
    """Draft the client's next issue, or `edition` when it is open (Draft now / Redraft).

    Claude writes letter.html + letter.json into its run folder; Django puts Matt's Intro and Signoff
    around it. Nothing is written to Notion here: Shared is marked when the letter is sent."""
    sync_articles(client)
    if not Article.objects.filter(client=client, notion_status="Reviewed", missing_in_notion=False).exists():
        Run.objects.create(kind="draft", client=client, finished=timezone.now(), output="skipped: no Reviewed articles")
        return None
    if edition is None:
        edition = planning_edition(client)
    elif edition.status == Edition.Status.DRAFT_FAILED:
        edition = edition_for(client, edition.send_at)
    elif edition.status != Edition.Status.PLANNING:
        return None  # Matt wrote or drafted it meanwhile: never draft a different month instead
    if not Edition.objects.filter(pk=edition.pk, status=Edition.Status.PLANNING).update(status=Edition.Status.DRAFTING):
        return edition  # someone else took it
    e = Edition.objects.get(pk=edition.pk)
    intro, signoff = _paragraphs(e.intro), _paragraphs(e.signoff)
    prompt = _prompt("draft.md", client=client.name,
                     shared_articles=shared_articles(client), reader_notes=reader_notes(client),
                     article_notes=article_notes(client),
                     theme=e.theme.strip() or "(none)", intro="\n\n".join(intro) or "(none)",
                     signoff="\n\n".join(signoff) or "(none)")
    run = run_claude("draft", prompt, client, keep_tmp=True)
    try:
        if run.exit_code != 0:
            raise ValueError(f"exit {run.exit_code}")
        letter, subject, preview = _read_letter(run.tmp)
    except Exception as ex:  # anything: an edition left in drafting would be locked with no way out
        if not isinstance(ex, ValueError):
            logger.exception("draft failed for edition %s", e.pk)
        Edition.objects.filter(pk=e.pk).update(status=Edition.Status.DRAFT_FAILED, send_error=f"draft failed: {ex}")
        return Edition.objects.get(pk=e.pk)
    finally:
        shutil.rmtree(run.tmp, ignore_errors=True)
    body = _html_paragraphs(e.intro) + letter + _html_paragraphs(e.signoff)
    Edition.objects.filter(pk=e.pk).update(
        status=Edition.Status.AWAITING_APPROVAL, body=body, subject=subject, preview_text=preview,
        send_error="", approved_at=None, test_sent_at=None, test_ok_at=None, test_hash="")
    return Edition.objects.get(pk=e.pk)
