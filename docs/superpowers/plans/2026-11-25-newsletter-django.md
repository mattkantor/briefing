# Newsletter Django App Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A local Django + Huey app that holds each client's readers and their notes, has Claude Code draft one letter per client into a Notion row that Django created, mirrors Notion articles and drafts, and sends approved letters at their send time through Postmark, with delivery and engagement tracking.

**Architecture:** One Django project (`config`) with one app (`newsletter`), SQLite in WAL mode, and Huey on its SQLite backend. Thin modules, one job each: `notion.py` and `postmark.py` (HTTP), `render.py`, `sync.py`, `harness.py` (drafting and collecting through `claude -p`), `sending.py`, `events.py` and `tasks.py` (the schedule). All outside calls go through `notion.py`, `postmark.py` and `subprocess`, which the tests mock.

**Tech Stack:** Python 3.13, Django 5.2 LTS, huey 2.5, httpx, python-dotenv, gunicorn, whitenoise, pytest + pytest-django. Managed with `uv`. Docker Compose on one DigitalOcean Droplet, Caddy for HTTPS, Claude Code CLI and `@notionhq/notion-mcp-server` (Node) in the image.

**Spec:** `docs/superpowers/specs/2026-11-25-newsletter-django-design.md` (revision 2, approved). Read it before any task.

## Global Constraints

- Project root `/Users/matthewkantor/dev/newsletter`; Django project at the root, next to `.claude/`. One app named `newsletter`.
- `TIME_ZONE = "America/Toronto"` (the Mac's zone), `USE_TZ = True`. Schedule times are local.
- Secrets only in `.env` (mode 600, git-ignored, never copied into the image): `POSTMARK_SERVER_TOKEN`, `NOTION_TOKEN`, `DJANGO_SECRET_KEY`, `ANTHROPIC_API_KEY`, `PERPLEXITY_API_KEY`.
- Other settings come from `.env`, with these defaults:
  - `SEND_ENABLED=false`
  - `TEST_TO=` (empty)
  - `FROM_EMAIL=`
  - `FROM_NAME=Matt Kantor`
  - `NOTION_NEWSLETTERS_DB=`
  - `DATA_DIR=<PROJECT_ROOT>/data` (`/data` in the container); it holds `db.sqlite3` and `huey.db`
  - `ALLOWED_HOSTS=localhost`
  - `DEBUG=false`
- `SEND_ENABLED` defaults off. When off, nothing is sent and nothing in Django or Notion changes.
- Recipient emails never go into Notion, a prompt or git. Reader notes never go into Notion or git, and go into the draft prompt unnamed.
- Django writes only these Notion properties: Title, Client, Send at, Status, Send error, Sent at, plus creating Newsletters rows. It never writes article rows or page content.
- Notion API version header `Notion-Version: 2022-06-28`.
- Supported blocks for sending: `paragraph`, `bulleted_list_item`; rich text with bold, italic, links. Anything else fails the send.
- The harness never runs with `--dangerously-skip-permissions`; it uses the explicit allowlist in `settings.HARNESS_ALLOWED_TOOLS`.
- Never commit `.env`, `data/`, `db.sqlite3*` or `huey.db*`.
- Production is one Droplet running Docker Compose with services `web`, `worker` and `caddy`, sharing one image and one `data` volume. The app runs as a non-root user.
- Locally there's no Docker. It runs as two separate processes: `uv run python manage.py runserver` and `uv run python manage.py run_huey`. Never require Docker on the Mac.
- Voice files live in the repo under `voice/` (already copied, along with the skill path changes). Nothing reads from `/Users/matthewkantor/dev/AI-Second-Brain` at runtime.

## Review Focus

1. **Postmark times out or the connection drops mid-call.** It's unknown whether the email went out, so the Delivery must stay `pending` with the error noted, never `failed`, which the retry action would resend. Test in Task 6.
2. **A Notion error after an edition is claimed** (network down, 5xx). The edition must go back to `awaiting_approval`, not stay stuck in `sending`. Test in Task 6.
3. **An approved page with an empty Subject.** It must fail with "Subject is empty", never send a blank subject. Test in Task 6.
4. **A client with no Reviewed articles on draft day.** No Edition and no empty Notion row; the Run records "skipped: no Reviewed articles". Test in Task 5.
5. **A Newsletters row Matt created by hand in Notion** (no Edition). Shown as unmatched and never sent. Test in Task 4.

---

### Task 1: Project scaffold, settings, git

**Files:**
- Create: `pyproject.toml`, `manage.py`, `config/settings.py`, `config/urls.py`, `config/__init__.py`, `newsletter/__init__.py`, `newsletter/apps.py`, `.gitignore`, `.env.example`, `README.md`, `pytest.ini` (or `[tool.pytest.ini_options]`)
- Test: `newsletter/tests/test_settings.py`

**Interfaces:**
- Produces: `settings.SEND_ENABLED: bool`, `TEST_TO`, `FROM_EMAIL`, `FROM_NAME`, `NOTION_TOKEN`, `NOTION_NEWSLETTERS_DB`, `POSTMARK_SERVER_TOKEN`, `HARNESS_ALLOWED_TOOLS: list[str]`, `HARNESS_TIMEOUT = 3600`, `PROJECT_ROOT: Path`, `DATA_DIR: Path`. The database is at `DATA_DIR / "db.sqlite3"`. `HUEY = SqliteHuey(filename=DATA_DIR / "huey.db")`, set as the `HUEY` setting for `huey.contrib.djhuey`. Static files go through whitenoise (`STATIC_ROOT = PROJECT_ROOT / "staticfiles"`).

- [ ] **Step 1:** `git init`; `uv init --python 3.13`; `uv add django~=5.2 huey httpx python-dotenv gunicorn whitenoise`; `uv add --dev pytest pytest-django`; `uv run django-admin startproject config .`; `uv run python manage.py startapp newsletter`.
- [ ] **Step 2:** Write `.gitignore` (`.env`, `db.sqlite3*`, `huey.db*`, `.venv/`, `__pycache__/`, `.claude/skills/newsletter-collect/.env`) and `.env.example` listing every key from Global Constraints with empty values.
- [ ] **Step 3: Write the failing test**

```python
def test_send_disabled_by_default(settings):
    assert settings.SEND_ENABLED is False

def test_timezone():
    from django.conf import settings
    assert settings.TIME_ZONE == "America/Toronto" and settings.USE_TZ
```

- [ ] **Step 4:** Run `uv run pytest newsletter/tests/test_settings.py -v`. Expected: FAIL.
- [ ] **Step 5:** In `config/settings.py`: `load_dotenv(PROJECT_ROOT / ".env")`. Read the env keys, with `SEND_ENABLED = os.environ.get("SEND_ENABLED", "").lower() == "true"`. Add `huey.contrib.djhuey` and `newsletter` to `INSTALLED_APPS`. Turn on SQLite WAL from a `connection_created` signal (`PRAGMA journal_mode=WAL`). Set `HARNESS_ALLOWED_TOOLS` to:
  - The Notion MCP server's tools, as `mcp__notion__<tool>`: `API-post-search`, `API-retrieve-a-page`, `API-get-block-children`, `API-patch-block-children`, `API-patch-page`, `API-post-database-query`, `API-post-page`, `API-retrieve-a-database`. Confirm the names against the pinned server version in Task 10.
  - `Read`, `Glob`, `WebFetch` and `Bash(python3 .claude/skills/newsletter-collect/perplexity_search.py:*)`.
  Admin is the only URL. Also create `.mcp.json` declaring server `notion`: `npx -y @notionhq/notion-mcp-server@<pinned>`, with env `NOTION_TOKEN` taken from the environment.
- [ ] **Step 6:** Run the tests. Expected: PASS. Also `uv run python manage.py check` reports no issues.
- [ ] **Step 7:** README: how to run (`uv run python manage.py runserver`, `uv run python manage.py run_huey`), and that `.env` must be `chmod 600`. Then commit: `git add -A && git commit -m "chore: scaffold django + huey project"`.

### Task 2: Models and admin

**Files:**
- Create: `newsletter/models.py`, `newsletter/admin.py`, migration
- Test: `newsletter/tests/test_models.py`

**Interfaces:**
- Produces (field names exact):
  - `Client(name, notion_page_id, articles_db_id, notion_option, send_weekday: int 0=Mon, send_time: time, active)`
  - `Recipient(client FK, name, email, reader_notes: TextField blank, active)`, unique `(client, email)`
  - `Article(client FK, notion_page_id unique, notion_url, title, link, source, summary, category, published: date null, notion_status, last_synced, missing_in_notion: bool)`
  - `Edition(client FK, notion_page_id unique null, notion_url, title, subject, notion_status, send_at: datetime, status, articles M2M Article, html, text, sent_at null)`. Status choices are `drafting`, `draft_failed`, `awaiting_approval`, `sending`, `sent`, `partial`.
  - `Delivery(edition FK, recipient FK, status, postmark_id, error, sent_at null)`, with status choices `pending`, `sent`, `failed`, unique `(edition, recipient)`
  - `Event(delivery FK, type, url, occurred_at, postmark_key unique)`, with type choices `delivered`, `open`, `click`, `bounce`
  - `Run(kind, client FK null, started, finished null, exit_code null, output)`, with kind choices `collect`, `draft`
  - `UnmatchedNotionRow(notion_page_id unique, notion_url, title, seen_at)`, for Review Focus 5
  - `next_send_at(client, now) -> datetime`: the next `send_weekday` at `send_time` strictly after `now`, local time.

- [ ] **Step 1: Write the failing tests:** `test_recipient_unique_per_client` (duplicate (client, email) raises `IntegrityError`; the same email at another client is allowed); `test_delivery_unique`; `test_event_postmark_key_unique`; `test_next_send_at` (send_weekday=1, send_time=09:00, now=Fri 2026-11-27 08:00 → Tue 2026-12-01 09:00 Toronto; now=Tue 2026-12-01 09:00 → Tue 2026-12-08 09:00).
- [ ] **Step 2:** Run them. Expected: FAIL (no models).
- [ ] **Step 3:** Implement the models and `next_send_at`, then run `makemigrations`.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Admin:
  - Recipient inline on Client.
  - Article admin is read-only, with list filters on client, notion_status and missing_in_notion, and `link` and `notion_url` as clickable links.
  - Edition admin: list shows client, title, send_at, status, notion_status. Only `send_at` is editable, and only while status is `drafting` or `awaiting_approval`. Delivery inline shows recipient, status, opened and clicked (derived from its Events).
  - The Delivery admin shows the `pending` ones.
  - UnmatchedNotionRow admin is read-only.
  - The "retry failed deliveries" action is added in Task 6.
- [ ] **Step 6:** Commit `feat: models and admin`.

### Task 3: Notion client and block renderer

**Files:**
- Create: `newsletter/notion.py`, `newsletter/render.py`
- Test: `newsletter/tests/test_render.py`

**Interfaces:**
- Produces in `notion.py` (httpx, bearer `NOTION_TOKEN`, raise on non-2xx):
  - `query_database(db_id, filter=None) -> list[dict]` (follows `next_cursor`)
  - `get_blocks(page_id) -> list[dict]` (top-level children, paginated)
  - `create_page(db_id, properties) -> dict`
  - `update_page(page_id, properties) -> dict`
  - Property builders: `title_prop(s)`, `select_prop(s)`, `text_prop(s)`, `date_prop(dt|None)`, and the reader `plain(prop) -> str` for title or rich_text properties.
- Produces in `render.py`: `render(blocks) -> tuple[str, str]` (html, text); `class UnsupportedBlock(Exception)` with the block type in its message; `links(blocks) -> list[str]`.

- [ ] **Step 1: Write the failing tests** using hand-built Notion block dicts:
  - `test_paragraph_bold_italic_link`: html contains `<p>`, `<strong>`, `<em>` and `<a href="https://x.com">`; text contains `x (https://x.com)`.
  - `test_bulleted_list_grouped`: consecutive bullets become one `<ul>`; in text they are `- ` lines.
  - `test_html_escaped`: `<script>` in the text comes out as `&lt;script&gt;`.
  - `test_unsupported_block_raises`: a `heading_2` raises `UnsupportedBlock` whose message contains `heading_2`.
  - `test_empty_paragraphs_dropped` and `test_links_extracted`.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement `render.py` (escape with `html.escape`) and `notion.py`. Leave `notion.py` untested; it's mocked everywhere else.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Commit `feat: notion client and block renderer`.

### Task 4: Sync (Notion → Django mirror)

**Files:**
- Create: `newsletter/sync.py`
- Test: `newsletter/tests/test_sync.py`

**Interfaces:**
- Consumes: `notion.query_database`, `notion.get_blocks`, `notion.plain`, `render.links`, the models.
- Produces: `sync_articles(client) -> None`, `sync_editions() -> None`, `sync_all() -> None`.

Article properties are mapped as in `notion-schema.md`: Title, Link, Source, Summary, Published, Category, Status. Edition rows are matched by page id against `NOTION_NEWSLETTERS_DB`.

- [ ] **Step 1: Write the failing tests** with `notion.query_database` and `get_blocks` patched:
  - `test_articles_upserted`: two rows create two Articles; running again with one title changed updates it, and the count stays 2.
  - `test_missing_flagged_not_deleted`: the second sync returns one row, so the other gets `missing_in_notion=True` and still exists.
  - `test_edition_fields_mirrored`: title, subject and notion_status are updated from the row.
  - `test_articles_used_from_links`: the page has links to A's link and to an outside URL, so `edition.articles` is exactly `{A}`.
  - `test_sent_edition_articles_frozen`: a `sent` edition's articles are left unchanged.
  - `test_unmatched_row_recorded` (Review Focus 5): a Newsletters row with no Edition creates one UnmatchedNotionRow, and running twice still leaves exactly one.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement. `sync_all` runs `sync_articles` for each active client, then `sync_editions`.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Commit `feat: notion sync`.

### Task 5: Harness: collect and draft through Claude Code

**Files:**
- Create: `newsletter/harness.py`, `prompts/collect.md`, `prompts/draft.md`, `newsletter/management/commands/draft.py`, `newsletter/management/commands/collect.py`
- Test: `newsletter/tests/test_harness.py`

**Interfaces:**
- Consumes: `notion.create_page`, `notion.update_page`, `notion.get_blocks`, the property builders, `sync.sync_all`, `next_send_at`.
- Produces:
  - `run_claude(kind, prompt, client=None) -> Run`. It runs `["claude", "-p", "--allowedTools", *settings.HARNESS_ALLOWED_TOOLS]` with `input=prompt` (stdin, so the notes never show up in a process listing), `cwd=PROJECT_ROOT` and `timeout=HARNESS_TIMEOUT`, then records the output (stdout + stderr) and the exit code. A timeout is recorded as exit code -1.
  - `reader_notes(client) -> str`, lines like `Reader 1: <notes>`, covering only active recipients with non-empty notes. It returns `"(none)"` when there are none.
  - `collect() -> Run` runs collect, then `sync_all()`.
  - `draft_client(client) -> Edition | None`.
- Both prompts:
  - Replace "the Notion connector" with "the Notion MCP tools".
  - Replace every `/Users/matthewkantor/dev/AI-Second-Brain/` with `voice/`.
  - Replace `/Users/matthewkantor/dev/newsletter` with `{project_root}`.
  - Change "only read from that folder, never change anything in it" to apply to `voice/`.
- `prompts/collect.md` is otherwise a verbatim copy of `~/.claude/scheduled-tasks/newsletter-collect-weekly/SKILL.md` (body only).
- `prompts/draft.md` is the body of `~/.claude/scheduled-tasks/newsletter-draft-weekly/SKILL.md`, with these changes:
  - It processes only the client `{client}`.
  - It writes the letter into the existing Notion page `{page_id}` and sets its Subject property, instead of creating a subpage.
  - It adds the block `Reader notes (use to shape the letter; never mention, quote or describe any reader):\n{reader_notes}`.
  - Placeholders are filled with `str.replace`.

`draft_client` flow:
1. `sync_articles(client)`. If the client has no Article with `notion_status="Reviewed"` and not missing, create a Run with output `skipped: no Reviewed articles` and return None.
2. Create the Edition (`drafting`, `send_at=next_send_at(client, now)`) and the Notion row (Title `Newsletter · YYYY-MM-DD`, Client `client.notion_option`, Send at, Status `Drafting`). Save its page id and URL.
3. `run_claude("draft", prompt, client)`.
4. If the exit code is 0 and `get_blocks(page_id)` is non-empty: Notion Status `Draft`, Edition `awaiting_approval`, then `sync_all()`. Otherwise: Edition `draft_failed`, Notion Status `Failed`, Send error `"draft failed: exit {code}"` or `"draft failed: empty page"`.

- [ ] **Step 1: Write the failing tests** (`subprocess.run` and `notion.*` patched):
  - `test_prompt_has_notes_not_identity`: recipient "Jane Doe", `jane@x.com`, notes "cares about margins". The stdin passed to claude contains "cares about margins" and contains neither "Jane" nor "jane@x.com".
  - `test_no_reviewed_skips` (Review Focus 4): no Edition is created, `create_page` is not called, and the Run output starts with "skipped".
  - `test_success_sets_awaiting`: exit 0 with a non-empty page gives Edition `awaiting_approval`, and `update_page` is called with Status `Draft`.
  - `test_nonzero_exit_fails`: Edition `draft_failed`, Notion Failed.
  - `test_empty_page_fails`.
  - `test_never_skips_permissions`: argv does not contain `--dangerously-skip-permissions`.
  - `test_prompt_portable`: with `PROJECT_ROOT=/app`, the stdin contains `/app` and contains neither `/Users/` nor `AI-Second-Brain`.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement, plus the `draft <client name>` and `collect` management commands calling `draft_client` and `collect`.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Commit `feat: claude harness for collect and draft`.

### Task 6: Sending

**Files:**
- Create: `newsletter/postmark.py`, `newsletter/sending.py`, `newsletter/management/commands/send_test.py`
- Modify: `newsletter/admin.py` (retry action)
- Test: `newsletter/tests/test_sending.py`

**Interfaces:**
- Produces in `postmark.py`:
  - `send_email(to, subject, html, text) -> str` (message id). It POSTs `https://api.postmarkapp.com/email` with `From: "{FROM_NAME} <{FROM_EMAIL}>"`, `TrackOpens: true`, `TrackLinks: "HtmlAndText"` and `MessageStream: "outbound"`.
  - `class PostmarkRejected(Exception)` for a non-2xx response. A network or timeout error raises `httpx.TransportError` as-is.
  - `message_events(message_id) -> list[dict]` (GET `/messages/outbound/{id}/details`, returns `MessageEvents`), used in Task 7.
- Produces in `sending.py`: `send_due(now=None) -> int` (editions sent), `deliver(edition) -> None`, `retry_failed(edition) -> int`.

`send_due` per edition, in the order the spec gives:
1. Skip unless `status == awaiting_approval`, `send_at <= now` and Notion Status is `Approved`. If `SEND_ENABLED` is off, log and `continue` with no writes.
2. Claim with `Edition.objects.filter(pk=e.pk, status="awaiting_approval").update(status="sending") == 1`.
3. Render the blocks and read the Subject. On `UnsupportedBlock`, an empty subject, no active recipients, or any `httpx.HTTPError` or Notion error: set the status back to `awaiting_approval` and Notion to `Failed` with the reason (best effort if Notion itself is down).
4. Save the snapshot (`html`, `text`, `subject`), then `deliver`.

`deliver`, for each active recipient without a Delivery:
- `get_or_create` the Delivery as `pending`.
- `PostmarkRejected` → `failed` with the error.
- `httpx.TransportError` → stays `pending` with the error.
- Success → `sent` with the postmark id and sent_at.
- Afterwards: all sent → `sent`; otherwise `partial`. Notion Status `Sent` plus Sent at, and for partial a Send error `"{n} deliveries failed"` (count non-sent).

`retry_failed` resends only `failed` Deliveries from the snapshot and recomputes the edition status the same way.

- [ ] **Step 1: Write the failing tests** (`notion.*` and `postmark.send_email` patched, `SEND_ENABLED=True` unless stated):
  - `test_not_before_send_at`: Approved with send_at in the future sends nothing.
  - `test_approved_late_sends`: send_at in the past, Approved → sent.
  - `test_only_approved` (parametrize Drafting, Draft, Sent, Failed): nothing sent.
  - `test_twice_sends_once`: two `send_due()` calls give `send_email` called once per recipient.
  - `test_send_disabled_changes_nothing`: Edition status and `update_page` are both untouched.
  - `test_unsupported_block_reverts`: Edition `awaiting_approval`, Notion `Failed` with the block type in the error, no email.
  - `test_empty_subject_fails` (Review Focus 3): Send error "Subject is empty".
  - `test_notion_error_after_claim_reverts` (Review Focus 2): `get_blocks` raises `httpx.ConnectError`, so the Edition goes back to `awaiting_approval`.
  - `test_reapprove_after_failure_picked_up`.
  - `test_partial`: one `PostmarkRejected` gives Edition `partial`, the others sent, and a Notion Send error of "1 deliveries failed".
  - `test_timeout_stays_pending` (Review Focus 1): `httpx.ReadTimeout` leaves the Delivery `pending`.
  - `test_retry_only_failed`: the retry resends only the failed one; `pending` and `sent` are untouched.
  - `test_snapshot_used_on_retry`: after the first send, changes to the Notion page are ignored and the retry sends `edition.html`.
  - `test_send_test_only_test_to`: the command sends to `TEST_TO` only and creates no Edition or Delivery records and makes no `update_page` call. It refuses if `TEST_TO` is empty.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 1b: Also write a failing test** `test_admin_send_at_change_updates_notion`: changing `send_at` through `EditionAdmin.save_model` calls `update_page` with `Send at`.
- [ ] **Step 3:** Implement:
  - `postmark.py` and `sending.py`.
  - `send_test <edition id>`, which renders from Notion live, not the snapshot.
  - The admin action "retry failed deliveries", calling `retry_failed`.
  - `EditionAdmin.save_model`, which pushes a changed `send_at` to the Notion `Send at` property.
  - On the Recipient admin, a read-only Delivery inline so each reader's history across editions is visible.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Commit `feat: sending with send-once rules`.

### Task 7: Engagement events

**Files:**
- Create: `newsletter/events.py`
- Test: `newsletter/tests/test_events.py`

**Interfaces:**
- Consumes: `postmark.message_events`.
- Produces: `fetch_events(now=None) -> int` (new events stored), covering `sent` Deliveries from the last 30 days.

Postmark `Type` maps to `Delivered→delivered`, `Opened→open`, `LinkClicked→click`, `Bounced→bounce`; other types are ignored. The URL for a click is `Details.Link`. `postmark_key = f"{message_id}:{Type}:{ReceivedAt}:{url}"`.

- [ ] **Step 1: Write the failing tests:** `test_events_stored_once` (two fetches of the same payload store 3 rows, not 6); `test_old_deliveries_skipped` (sent 31 days ago, not queried); `test_unknown_type_ignored`.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement using `get_or_create` on `postmark_key`.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Commit `feat: postmark engagement events`.

### Task 8: Huey schedule and catch-up

**Files:**
- Create: `newsletter/tasks.py`
- Test: `newsletter/tests/test_tasks.py`

**Interfaces:**
- Consumes: `harness.collect`, `harness.draft_client`, `sync.sync_all`, `sending.send_due`, `events.fetch_events`.
- Produces: `collect_due(now) -> bool`, `draft_due(client, now) -> bool`. True when no successful (exit 0) Run of that kind (and client) has *finished* since the most recent Monday 08:00 (collect) or Friday 08:00 (draft) at or before `now`, and `now` is past that time. A Run with "skipped" output counts as success for draft.

Periodic tasks (`huey.contrib.djhuey.db_periodic_task`), each wrapped in `@lock_task(<name>)`:
- `collect_task`: hourly at minute 0. Runs if `collect_due`. Firing hourly covers both the Monday 08:00 run and catch-up.
- `draft_task`: hourly at minute 0, per active client, if `draft_due`.
- `sync_task`: `*/15`.
- `send_task`: `*/5`.
- `events_task`: hourly at minute 30.

- [ ] **Step 1: Write the failing tests:**
  - `test_collect_due_monday_morning`: Mon 08:00 with no runs → True.
  - `test_collect_not_due_after_success`: a success at Mon 08:05 makes Mon 09:00 False.
  - `test_collect_catch_up`: Wed 10:00 with the last success the previous week → True.
  - `test_collect_not_due_sunday`: Sun with a success last Monday → False.
  - `test_failed_run_still_due`: exit 1 at Mon 08:05 makes Mon 09:00 True.
  - `test_draft_due_per_client`: client A done and client B not → B only.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the whole suite, `uv run pytest -v`. Expected: all PASS.
- [ ] **Step 5:** Commit `feat: huey schedule with catch-up`.

### Task 9: Skill and Notion changes

**Files:**
- Modify: `.claude/skills/newsletter-draft/SKILL.md`, `.claude/skills/newsletter-draft/template.md`, `notion-schema.md`. Mirror the same edits into `.agents/skills/newsletter-draft/` so the two copies don't drift.

No code tests; this task is checked by a real draft in Task 10.

- [ ] **Step 1: `SKILL.md`**
  - Inputs section: when given a client name, a Notion page id and reader notes, process only that client.
  - Step 2f becomes: write the letter into that page's body and set its Subject property. Don't create a subpage, and don't change Title, Client, Send at or Status.
  - New step after 2c: reader notes shape the theme, ideas, examples and depth. Never mention, quote, describe or single out a reader. With "(none)", use the Profile alone.
  - The ending line reports the page link.
- [ ] **Step 2: `template.md`.** Add a **Welcome** section before **Opening**, with the spec's wording:
  - Two to four sentences, a personal hello in Matt's voice that leads into the theme.
  - It reads like the start of an email to people he knows, not a LinkedIn post: no hook line, no one-sentence-per-line layout, no hashtags or calls to action.
  - Facts only from this edition's articles, the Profile and `author.md`. Nothing invented about what Matt has been doing, no selling, no other client named.
  - Opening is the first sentence(s) after the Welcome.
- [ ] **Step 3: `notion-schema.md`.** Add the Newsletters database table from the spec, and note that draft subpages are the old format, kept but no longer created.
- [ ] **Step 4: Notion wording**, in both skills:
  - The voice paths already point at `voice/` (done 2026-11-25).
  - "Notion connector" becomes "Notion MCP tools".
  - In `perplexity_search.py`, fall back to `os.environ["PERPLEXITY_API_KEY"]` when its `.env` is absent.
- [ ] **Step 5:** Commit `docs: draft skill writes into Django-created page with reader notes and welcome`.

### Task 10: Docker and deploy files

**Files:**
- Create: `Dockerfile`, `.dockerignore`, `compose.yaml`, `Caddyfile`, `deploy/entrypoint.sh`, `deploy/backup.sh`, `newsletter/tests/test_deploy.py`

These files are for the Droplet only. Nothing in this task builds or runs Docker on the Mac; the image is first built and checked on the Droplet in Task 11.

**Interfaces:**
- Consumes: settings from Task 1 (`DATA_DIR`, `ALLOWED_HOSTS`), `.mcp.json`, the `run_huey` command.
- Produces:
  - Image `newsletter`.
  - `compose.yaml` with three services:
    - `web`: `gunicorn config.wsgi -b 0.0.0.0:8000`, not published to the host.
    - `worker`: `python manage.py run_huey`.
    - `caddy`: ports 80/443, its own `caddy_data` volume, reverse-proxying `{$ADMIN_HOST}` to `web:8000`.
    `web` and `worker` both use `env_file: .env`, `DATA_DIR=/data`, the volume `data:/data` and `restart: unless-stopped`.

**Dockerfile:**
- `python:3.13-slim`.
- Install `nodejs`/`npm` (from NodeSource LTS), `rsync`, `sqlite3`.
- `npm install -g @anthropic-ai/claude-code@<pinned> @notionhq/notion-mcp-server@<pinned>`. Change `.mcp.json` to call the installed binary instead of `npx`.
- `uv sync --frozen --no-dev`, then `collectstatic`.
- Non-root user `app` owning `/data`. `HOME=/data/home`, so Claude Code's config persists on the volume.
- `.dockerignore` excludes `.env`, `data/`, `.venv/`, `.git/` and `.claude/skills/newsletter-collect/.env`.

**Scripts:**
- `deploy/entrypoint.sh`: for `web` only, `migrate --noinput` before exec. Both services create `/data/backups` if missing.
- `deploy/backup.sh`: `sqlite3 /data/db.sqlite3 ".backup /data/backups/db-$(date +%F).sqlite3"`, then delete all but the newest 14. Called daily at 03:00 by a Huey periodic task `backup_task`, added to `tasks.py`.
- [ ] **Step 1: Write the failing test** `test_deploy.py`:
  - `test_dockerignore_excludes_secrets`: `.dockerignore` lists `.env`, `data/` and `.claude/skills/newsletter-collect/.env`, and does **not** exclude `voice/` or `.claude/`.
  - `test_voice_files_present`: every `voice/...` path named in `.claude/skills/newsletter-draft/SKILL.md` exists in the repo.
- [ ] **Step 2:** Run it. Expected: FAIL.
- [ ] **Step 3:** Write the files above.
- [ ] **Step 4:** Run `uv run pytest newsletter/tests/test_deploy.py -v`. Expected: PASS.
- [ ] **Step 5:** Locally, without Docker, start `runserver` and `run_huey` as two processes. Admin loads, and `claude mcp list` (run in the project root) shows `notion` connected. Record the real `mcp__notion__*` tool names and fix `HARNESS_ALLOWED_TOOLS` if they differ.
- [ ] **Step 6:** Commit `feat: docker compose deploy for digitalocean`.

### Task 11: Go-live on DigitalOcean (with Matt)

Every step here touches real services or costs money. Do each one with Matt, in order.

- [ ] **Step 0: Infrastructure.**
  - Matt creates a private GitHub repo; push.
  - Matt creates a Droplet (Ubuntu LTS, 2 GB, Toronto region, weekly backups on, his SSH key) with a firewall allowing 22, 80 and 443.
  - Point a DNS A record (subdomain of Matt's choosing) at it.
  - On the Droplet: install Docker, clone the repo with a read-only deploy key, write `.env` (`chmod 600`) including `ANTHROPIC_API_KEY`, `PERPLEXITY_API_KEY`, `ALLOWED_HOSTS` and `ADMIN_HOST`.
  - `docker compose up -d --build`.
  - Admin loads over HTTPS.
- [ ] **Step 0b: Container checks on the Droplet.**
  - `docker compose exec web python manage.py check --deploy` (warnings only about HTTPS behind Caddy are OK).
  - `docker compose exec worker claude --version`.
  - `docker compose exec worker claude mcp list` shows `notion` connected.
  - `docker compose exec worker sqlite3 /data/db.sqlite3 "pragma journal_mode;"` prints `wal`.

All later steps run inside the container (`docker compose exec web …` or `docker compose exec worker …`) on the Droplet.

- [ ] **Step 1:** Matt creates a Notion internal integration and puts the token in `.env`. Through the Notion connector, create the "Newsletters" database under NewsBot with the spec's properties plus `Sent at` (date): Status options `Drafting`, `Draft`, `Approved`, `Sent`, `Failed`, and one Client option per client. Matt shares NewsBot (which covers the client article databases and Newsletters) with the integration. Put the database id in `.env`.
- [ ] **Step 2:** Matt verifies the sender in Postmark and adds the server token, `FROM_EMAIL` and `TEST_TO` to `.env`. Run `chmod 600 .env`.
- [ ] **Step 3:** `migrate`, `createsuperuser`. In admin, add the three Clients (Notion page and articles database ids from `notion-schema.md`), then their Recipients and reader notes.
- [ ] **Step 4:** `uv run python manage.py shell -c "from newsletter.sync import sync_all; sync_all()"`. Check that the Article counts match Notion.
- [ ] **Step 5:** `uv run python manage.py draft Becht`. Check that the Notion row reaches Draft, the letter starts with a Welcome paragraph, it reveals no reader notes, and the Edition is `awaiting_approval` with its articles linked.
- [ ] **Step 6:** `uv run python manage.py send_test <id>`. Matt checks the email in his inbox.
- [ ] **Step 7:** Start `run_huey` with `SEND_ENABLED` still off. Over one cycle, confirm that the sync, send (log only) and events tasks run.
- [ ] **Step 8 (Matt approves):** Switch off the two desktop scheduled tasks, `newsletter-collect-weekly` and `newsletter-draft-weekly`.
- [ ] **Step 9 (Matt approves):** Set `SEND_ENABLED=true` and restart the consumer.
