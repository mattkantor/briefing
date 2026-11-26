import logging
import os
import shutil
import subprocess
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from . import notion
from .models import Article, Edition, Run, next_send_at
from .sync import sync_all, sync_articles

logger = logging.getLogger(__name__)


def _prompt(name, **v):
    t = (Path(__file__).resolve().parent.parent / "prompts" / name).read_text()
    t = t.replace("{project_root}", str(settings.PROJECT_ROOT))
    t = t.replace("{client}", v.get("client", "")).replace("{page_id}", v.get("page_id", ""))
    t = t.replace("{shared_articles}", v.get("shared_articles", ""))
    # reader_notes last so user-entered text is never rescanned for placeholders
    return t.replace("{reader_notes}", v.get("reader_notes", ""))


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


def collect():
    run = run_claude("collect", _prompt("collect.md"))
    sync_all()
    return run


def draft_client(client):
    sync_articles(client)
    if not Article.objects.filter(client=client, notion_status="Reviewed", missing_in_notion=False).exists():
        Run.objects.create(kind="draft", client=client, finished=timezone.now(), output="skipped: no Reviewed articles")
        return None
    now = timezone.now()
    send_at = next_send_at(client, now)
    title = f"Newsletter · {timezone.localdate()}"
    page = notion.create_page(settings.NOTION_NEWSLETTERS_DB, {
        "Title": notion.title_prop(title),
        "Client": notion.select_prop(client.notion_option),
        "Send at": notion.date_prop(send_at),
        "Status": notion.select_prop("Drafting"),
    })
    edition = Edition.objects.create(
        client=client, notion_page_id=page["id"], notion_url=page.get("url", ""),
        title=title, send_at=send_at, status=Edition.Status.DRAFTING,
    )
    prompt = _prompt("draft.md", client=client.name, page_id=page["id"],
                     shared_articles=shared_articles(client), reader_notes=reader_notes(client))
    err = ""
    try:
        run = run_claude("draft", prompt, client)
        if run.exit_code != 0:
            err = f"draft failed: exit {run.exit_code}"
        elif not notion.get_blocks(page["id"]):
            err = "draft failed: empty page"
        else:
            notion.update_page(page["id"], {"Status": notion.select_prop("Draft")})
    except Exception as e:
        err = f"draft failed: {type(e).__name__}: {e}"
    if err:
        edition.status = Edition.Status.DRAFT_FAILED
        edition.save(update_fields=["status"])
        try:
            notion.update_page(page["id"], {"Status": notion.select_prop("Failed"), "Send error": notion.text_prop(err)})
        except Exception:
            logger.exception("could not mark Notion row Failed for %s", page["id"])
        return edition
    edition.status = Edition.Status.AWAITING_APPROVAL
    edition.save(update_fields=["status"])
    sync_all()
    return edition
