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

from . import notion
from .models import Article, Client, Edition, Run, next_send_at
from .sync import sync_all, sync_articles

logger = logging.getLogger(__name__)


PLACEHOLDERS = ("project_root", "client", "page_id", "shared_articles", "reader_notes", "theme", "intro", "signoff", "articles")


def _prompt(name, **v):
    t = (Path(__file__).resolve().parent.parent / "prompts" / name).read_text()
    v["project_root"] = str(settings.PROJECT_ROOT)
    # one pass, so user-entered text (reader notes, theme, intro) is never rescanned for placeholders
    return re.sub(r"\{(\w+)\}", lambda m: v.get(m[1], "") if m[1] in PLACEHOLDERS else m[0], t)


# ponytail: claude gets only these env vars; that, not the tool rules, is what keeps
# POSTMARK_SERVER_TOKEN / DJANGO_SECRET_KEY away from a prompt-injected WebFetch.
CLAUDE_ENV = ("PATH", "HOME", "LANG", "USER", "LOGNAME", "TMPDIR", "SHELL", "ANTHROPIC_API_KEY", "NOTION_TOKEN", "PERPLEXITY_API_KEY", "DISABLE_AUTOUPDATER")


def run_claude(kind, prompt, client=None):
    run = Run.objects.create(kind=kind, client=client)
    argv = [
        "claude", "-p",
        "--mcp-config", str(Path(settings.PROJECT_ROOT) / ".mcp.json"),
        "--strict-mcp-config",
        "--allowedTools", ",".join(settings.HARNESS_ALLOWED_TOOLS),
        "--disallowedTools", ",".join(settings.HARNESS_DISALLOWED_TOOLS),
        "--output-format", "text",
    ]
    try:
        # collect's --exclude file. Fresh dir each run: Write can't overwrite a file it hasn't Read,
        # and a leftover list would be a stale exclude.
        tmp = Path(settings.PROJECT_ROOT) / "data" / "tmp"
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True, exist_ok=True)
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


def theme_articles(client, today=None):
    # ponytail: "this month" = every Reviewed row plus New rows published in the last 35 days;
    # New rows never leave New, so without the date cut they'd pile up forever.
    since = (today or timezone.localdate()) - timedelta(days=35)
    rows = client.article_set.filter(missing_in_notion=False).filter(
        models.Q(notion_status="Reviewed") | models.Q(notion_status="New", published__gte=since)
    ).order_by("published", "id")
    return "\n".join(
        f"- [{a.notion_status}] {a.published or 'no date'} | {a.source} | {a.category} | {a.title}: {a.summary}"
        for a in rows
    )


def _title(send_at):
    return f"Newsletter · {timezone.localtime(send_at):%B %Y}"


def _props(page_id):
    return notion.get_page(page_id).get("properties") or {}


def planning_edition(client):
    """The client's Planning edition for its next send, created in Notion if there is none."""
    send_at = next_send_at(client, timezone.now())
    # the Monday collect before a Tuesday send: that issue is already drafted, so plan the one after
    open_ = (Edition.Status.PLANNING, Edition.Status.DRAFT_FAILED)
    if Edition.objects.filter(client=client, send_at=send_at).exclude(status__in=open_).exists():
        send_at = next_send_at(client, send_at)
    e = Edition.objects.filter(client=client, status=Edition.Status.PLANNING, missing_in_notion=False).order_by("-id").first()
    if e:
        if e.send_at != send_at:  # a month with no draft (nothing Reviewed): roll it forward
            notion.update_page(e.notion_page_id, {"Send at": notion.date_prop(send_at), "Title": notion.title_prop(_title(send_at))})
            e.send_at, e.title = send_at, _title(send_at)
            e.save(update_fields=["send_at", "title"])
        return e
    props = {
        "Title": notion.title_prop(_title(send_at)),
        "Client": notion.select_prop(client.notion_option),
        "Send at": notion.date_prop(send_at),
        "Status": notion.select_prop("Planning"),
    }
    # a retry after a failed draft starts a fresh page; keep the Theme, Intro and Signoff Matt wrote
    failed = Edition.objects.filter(client=client, status=Edition.Status.DRAFT_FAILED, send_at=send_at).order_by("-id").first()
    if failed:
        old = _props(failed.notion_page_id)
        for k in ("Theme", "Intro", "Signoff"):
            if notion.plain(old.get(k)).strip():
                props[k] = notion.text_prop(notion.plain(old.get(k)))
    page = notion.create_page(settings.NOTION_NEWSLETTERS_DB, props)
    return Edition.objects.create(
        client=client, notion_page_id=page["id"], notion_url=page.get("url", ""),
        title=_title(send_at), send_at=send_at, status=Edition.Status.PLANNING,
    )


def suggest_themes(client):
    articles = theme_articles(client)
    if not articles or not settings.NOTION_NEWSLETTERS_DB:
        return None
    e = planning_edition(client)
    run = run_claude("themes", _prompt("themes.md", client=client.name, articles=articles), client)
    if run.exit_code == 0 and run.output.strip():
        notion.update_page(e.notion_page_id, {"Theme ideas": notion.text_prop(run.output.strip())})
    return run


def collect():
    run = run_claude("collect", _prompt("collect.md"))
    sync_all()
    for c in Client.objects.filter(active=True):
        try:
            suggest_themes(c)
        except Exception:
            logger.exception("theme ideas failed for client %s (%s)", c.pk, c.name)
    return run


def _paragraphs(intro):
    return [p.strip() for p in re.split(r"\n\s*\n", intro) if p.strip()]


def draft_client(client, edition=None):
    """Draft the client's next issue, or `edition` when it is a Planning row (Draft now after a reset)."""
    sync_articles(client)
    if not Article.objects.filter(client=client, notion_status="Reviewed", missing_in_notion=False).exists():
        Run.objects.create(kind="draft", client=client, finished=timezone.now(), output="skipped: no Reviewed articles")
        return None
    if not (edition and edition.status == Edition.Status.PLANNING):
        edition = planning_edition(client)
    page_id = edition.notion_page_id
    err = ""
    try:
        props = _props(page_id)
        theme, intro = notion.plain(props.get("Theme")).strip(), notion.plain(props.get("Intro")).strip()
        signoff = _paragraphs(notion.plain(props.get("Signoff")))
        notion.update_page(page_id, {"Status": notion.select_prop("Drafting")})
        edition.status = Edition.Status.DRAFTING
        edition.save(update_fields=["status"])
        paras = _paragraphs(intro)
        if paras:  # Django writes Matt's intro; Claude appends after it and must leave it alone
            notion.append_blocks(page_id, [notion.paragraph(t) for t in paras])
        prompt = _prompt("draft.md", client=client.name, page_id=page_id,
                         shared_articles=shared_articles(client), reader_notes=reader_notes(client),
                         theme=theme or "(none)", intro="\n\n".join(paras) or "(none)",
                         signoff="\n\n".join(signoff) or "(none)")
        run = run_claude("draft", prompt, client)
        if run.exit_code != 0:
            err = f"draft failed: exit {run.exit_code}"
        else:
            blocks = notion.get_blocks(page_id)
            if len(blocks) <= len(paras):
                err = "draft failed: empty page"
            elif [notion.block_text(b).strip() for b in blocks[:len(paras)]] != paras:
                err = "draft failed: the Intro at the top of the page was changed"
            else:
                if signoff:  # Django writes Matt's signoff last, so no editing pass can touch it
                    notion.append_blocks(page_id, [notion.paragraph(t) for t in signoff])
                notion.update_page(page_id, {"Status": notion.select_prop("Draft")})
    except Exception as e:
        err = f"draft failed: {type(e).__name__}: {e}"
    if err:
        edition.status = Edition.Status.DRAFT_FAILED
        edition.save(update_fields=["status"])
        try:
            notion.update_page(page_id, {"Status": notion.select_prop("Failed"), "Send error": notion.text_prop(err)})
        except Exception:
            logger.exception("could not mark Notion row Failed for %s", page_id)
        return edition
    edition.status = Edition.Status.AWAITING_APPROVAL
    edition.save(update_fields=["status"])
    sync_all()
    return edition
