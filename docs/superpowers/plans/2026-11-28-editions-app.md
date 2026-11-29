# Editions App Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Editions live only in Django, edited in a TipTap editor inside a client-focused app at `/`. Articles stay in Notion.

**Architecture:** A new `newsletter/app/` package holds the views, urls and templates for the pages. `newsletter/emailhtml.py` replaces the Notion block renderer for letters. The draft run writes files that Django reads. Sending uses `edition.body`. Notion edition code is removed last, after a one-time import.

**Tech Stack:** Django 5.2, Huey, htmx 2 (CDN, pinned), Tailwind browser build (CDN, pinned), TipTap 2 via esm.sh (pinned), stdlib `html.parser`, Postmark API, pytest.

**Spec:** `docs/superpowers/specs/2026-11-28-editions-app-design.md`

## Global Constraints

- Every app view is staff-only (`staff_member_required`). Mutating views are POST with CSRF.
- Email HTML allowlist: `p, br, strong, b, em, i, a[href http(s)/mailto], ul, ol, li, h2, h3, blockquote, img[src https, alt], div[data-callout]`.
- Claims use filter-update, as in `send_due` today.
- `fingerprint(body, subject, preview)` = sha256 hex of those three strings joined with `"\0"`.
- No npm and no build step. CDN versions are pinned exactly. Check each URL with `curl -sI` (expect 200) before using it.
- `SEND_ENABLED` is never changed.
- Order: Tasks 1–7 keep the Notion edition code working. Task 8 removes it.

## Review Focus

1. **Autosave arrives after the send claim.** Saving while `sending` or `sent` must be refused (409), and the snapshot must not change. Test in Task 4 (`test_save_refused_while_sending`).
2. **Pasted HTML with scripts, styles, `javascript:` links or `http:` images.** It must be stripped by `clean`. Test in Task 2 (`test_clean_strips_dangerous`).
3. **A draft run writes no `letter.json`, or writes invalid JSON.** The draft must fail with an error saved on the edition, and the body must stay untouched. Test in Task 3 (`test_draft_missing_files_fails`).
4. **Ticking an article while Notion is down.** The tick box must show the error, and the local copy must not change. Test in Task 7 (`test_tick_notion_error`).
5. **Running the import twice, or on trashed pages.** Nothing is duplicated, and trashed pages are skipped. Test in Task 1 (`test_import_idempotent_skips_trash`).

---

### Task 1: New Edition fields and the Notion import

**Files:** `newsletter/models.py`, migration `0008_edition_body.py`, new `newsletter/management/commands/import_notion_editions.py`, new `newsletter/tests/test_import.py`

**Produces:** `Edition.body` (TextField, blank), `theme_ideas` (TextField, blank), `approved_at` (DateTimeField, null), `send_error` (TextField, blank). The data migration copies `html` into `body` for sent and partial editions.

- [ ] Test `test_import_copies_fields_and_body`. With Notion mocked (`get_page` returns Theme, Intro, Signoff, Theme ideas, Subject and Preview text; `get_blocks` returns two paragraphs), it asserts that the fields are set and that `body == render.render(blocks)[0]`.
- [ ] Test `test_import_idempotent_skips_trash`. A page with `in_trash: True` is left unchanged. A second run gives the same result.
- [ ] Implement it. It prints one line per edition: `imported`, `skipped (trash)` or `skipped (no page)`.
- [ ] Run `uv run pytest -q` and expect everything to pass.

### Task 2: emailhtml.py

**Files:** new `newsletter/emailhtml.py`, new `newsletter/tests/test_emailhtml.py`

**Produces:** `clean(html: str) -> str`, `to_email(html: str) -> str`, `to_text(html: str) -> str`, `links(html: str) -> list[str]` (in order, de-duplicated), `fingerprint(body, subject, preview) -> str`.

- [ ] Test `test_clean_keeps_allowlist`: `<p><strong>a</strong> <a href="https://x">l</a></p><div data-callout><p>c</p></div><img src="https://i/x.png" alt="x">` comes out unchanged.
- [ ] Test `test_clean_strips_dangerous`. Each of these is removed:
  - `<script>` (its text too),
  - `<style>` (its text too),
  - `onclick` attributes,
  - `href="javascript:..."`,
  - `<img src="http://...">`,
  - `<span style>`, which is unwrapped and its text kept.
- [ ] Test `test_to_email_inlines_styles`:
  - a callout becomes `<table role="presentation"` with `background`,
  - an `img` gets `max-width:100%`,
  - a `blockquote` gets `border-left`.
- [ ] Test `test_to_text`:
  - `<p>Hi <a href="https://x">there</a></p><ul><li>a</li></ul>` becomes `"Hi there (https://x)\n\n- a"`,
  - a link whose text equals its URL is not repeated,
  - an image becomes `[image: alt]`.
- [ ] Test `test_links`.
- [ ] Implement it with an `HTMLParser` subclass that keeps a tag stack. `to_email` and `to_text` call `clean` first.

### Task 3: Draft and theme ideas write to Django

**Files:** `newsletter/harness.py`, `config/settings.py` (Notion tools read-only: drop `patch-block-children`, `patch-page`, `post-page`), `prompts/draft.md`, `.claude/skills/newsletter-draft/{SKILL.md,template.md}` and the `.agents/` copies, `newsletter/tests/test_harness.py`

**Consumes:** `emailhtml.clean`, `emailhtml.links`.

**Produces:**
- `run_claude(kind, prompt, client=None, tmp=None)`, where each run uses `data/tmp/<run.pk>/`. The prompt gets a `{tmp}` placeholder, and the run's folder is removed after Django has read it.
- `edition_for(client, send_at) -> Edition`. It gets or creates the Planning edition for that exact `send_at`, carries Theme, Intro and Signoff over from a `draft_failed` edition for the same send, and never rolls forward.
- `planning_edition(client)` becomes `edition_for(client, <next send not yet drafted>)`.
- `suggest_themes` saves `edition.theme_ideas`.
- `draft_client(client, edition=None)`. Claude writes `{tmp}/letter.html` and `{tmp}/letter.json`. Django checks both, builds `body = intro paragraphs + clean(letter.html) + signoff paragraphs`, saves body, subject and preview, and sets `awaiting_approval`. On any problem it sets `draft_failed` with `send_error`. Claude no longer writes to Notion or marks Shared.

Steps:
- [ ] Tests:
  - `test_draft_reads_files_and_builds_body`: the mocked subprocess writes the two files into the `tmp` path given in the prompt.
  - `test_draft_missing_files_fails`
  - `test_draft_bad_json_fails`
  - `test_edition_for_no_roll_forward`
  - `test_themes_saved_on_edition`
  - `test_tmp_dir_per_run`: two runs get different folders.
- [ ] Update the existing harness tests that assert Notion `create_page`, `update_page` or `append_blocks`.
- [ ] Update the prompt and skill text. The Save step becomes: write `letter.html` (only `<p>`, `<a>`, `<strong>`, `<em>`, `<ul><li>`) and `letter.json`. Remove the Mark used step.

### Task 4: workflow and sending use the body

**Files:** `newsletter/workflow.py`, `newsletter/sending.py`, `newsletter/management/commands/send_test.py`, `newsletter/tests/test_workflow.py`, `newsletter/tests/test_sending.py`

**Consumes:** `emailhtml.*`, `notion.update_page` (articles only).

**Produces:**
- `save_letter(e, body, subject, preview) -> None`. It raises `ValueError` while `drafting`, `sending`, `sent` or `partial`. It cleans the body and clears `approved_at` when anything changes. A first non-empty body in `planning` sets the status to `awaiting_approval`.
- `working_set(e)` = the articles linked in the body plus Reviewed ones.
- `reset(e, status)`. Nothing is done to a Notion page. It clears body, subject, preview, `approved_at`, the test fields and `send_error`.
- `approve(e)` and `unapprove(e)`. Approve requires `awaiting_approval` and a non-empty subject.
- `steps(e)` and `actions(e)`. These add `approve` and `unapprove`, and work out "test fresh" with `fingerprint(e.body, e.subject, e.preview_text) == e.test_hash`.
- `months()` and `issue(client, month)`, used by the app (the month is a `date` on the first of the month).
- `sending.send_test(e)` uses the body.
- `send_due`:
  1. Selects editions that are `awaiting_approval`, have `approved_at` set, and have `send_at <= now`.
  2. Claims each one.
  3. Snapshots `html = to_email(body)` and `text = to_text(body)`.
  4. Sets `e.articles` from `links(html)`.
  5. Marks those articles Shared in Notion and locally. Failures are logged and don't block the send.
  6. Delivers.
  7. On an error it reverts to `awaiting_approval`, clears `approved_at` and sets `send_error`.
- `_finish` makes no Notion write.

Steps:
- [ ] Tests:
  - `test_save_refused_while_sending`
  - `test_save_clears_approval`
  - `test_first_body_marks_drafted`
  - `test_send_requires_approved_at`
  - `test_send_marks_shared_from_snapshot`
  - `test_send_error_unapproves`
  - `test_test_fresh_until_edit`
- [ ] Rewrite the Notion-mocking tests in `test_sending.py` to use the body.

### Task 5: Postmark preview

**Files:** `newsletter/postmark.py`, `newsletter/tests/test_sending.py`

**Produces:** `postmark.render_preview(model: dict) -> str`.
- It runs `GET /templates/{POSTMARK_TEMPLATE}`, cached with `functools.lru_cache` (`# ponytail:` comment: a template edit needs a restart).
- It then runs `POST /templates/validate` with `Subject`, `HtmlBody`, `TextBody`, `LayoutTemplate`, `TemplateType` and `TestRenderModel=model`.
- It returns `HtmlBody.RenderedContent` and raises `PostmarkRejected` on an error.

Steps:
- [ ] Test `test_render_preview` with `httpx` mocked.

### Task 6: App shell, clients, recipients, past editions, activity

**Files:**
- new `newsletter/app/__init__.py`, `views.py`, `urls.py`
- `templates/app/base.html`, `sidebar.html`, `client_settings.html`, `recipients.html`, `recipient_row.html`, `past.html`, `past_edition.html`, `activity.html`
- `config/urls.py` (include `newsletter.app.urls` at `""`, keep `admin/`)
- new `newsletter/tests/test_app.py`

**URLs:**
- `/`
- `/<yyyy-mm>/<int:client_pk>/` (the issue page, Task 7)
- `/clients/new/`
- `/clients/<pk>/settings/`
- `/clients/<pk>/recipients/` (GET; POST add)
- `/recipients/<pk>/` (POST edit, htmx row)
- `/clients/<pk>/past/`
- `/editions/<pk>/` (read-only sent edition, with delivery, open and click rows)
- `/activity/`

**Base:**
- Pinned scripts: htmx and `@tailwindcss/browser`.
- A top bar with the month picker (`<select>` that navigates on change), Activity, and Settings ↗ linking to `/admin/`.
- The sidebar lists active clients, each with the label of its next step for the chosen month from `workflow.steps`.
- Tabs: This issue · Past · Recipients · Client settings.

Steps:
- [ ] Tests:
  - every page returns 200 for staff and redirects to login for anonymous users,
  - `/` redirects to the current month and the first client with an open step,
  - adding a recipient works,
  - a duplicate email shows a form error,
  - the past page shows the delivery counts,
  - client settings saves.

### Task 7: Issue page

**Files:**
- `newsletter/app/views.py`, `urls.py`
- `templates/app/issue.html`, `checklist.html`, `articles.html`
- new `static/app/editor.js`
- `newsletter/tests/test_app.py`

**Views:**
- `issue` (GET). With no edition it shows **Start this issue** (POST, which calls `edition_for`).
- `save` (POST, returns JSON `{saved_at}`, or 409 with a message).
- `checklist` (GET partial; polls every 5 seconds while `drafting`).
- `action/<name>` (POST: draft_now, send_test, mark_good, approve, unapprove, redraft, repick, returning the checklist partial). This reuses the logic in `newsletter/views.py`, which moves here.
- `fields` (POST: theme, intro, signoff, send_at).
- `articles` (GET partial, which calls `sync_articles(client)` first).
- `tick/<article_pk>` (POST, writes Reviewed or New to Notion, then locally; returns the row).
- `preview` (GET, an iframe source rendered with `render_preview`; falls back to `to_email(body)` with a note).

**editor.js:**
- TipTap with StarterKit (headings 2 and 3), Link and Image (URL prompt), plus a custom `Callout` node (`div[data-callout]`, content `paragraph+`).
- A toolbar.
- Autosave 1.5 seconds after typing stops, with a status line.
- A `beforeunload` warning while there are unsaved changes.
- Read-only while `data-locked`.
- A Write/Preview toggle that swaps in the iframe.

Steps:
- [ ] Tests:
  - the issue page renders the editor with the body,
  - Start this issue creates a Planning edition for the month's send,
  - `save` returns 409 while sending,
  - approve then save clears the approval,
  - ticking writes to Notion (mocked) and updates the local copy,
  - `test_tick_notion_error`,
  - a Shared article can't be ticked,
  - the preview falls back when Postmark raises,
  - `send_at` edits are refused once sending has started.
- [ ] Check it by hand in a browser: write, autosave, reload and see the text kept, a callout, an image by URL, preview, Send test.

### Task 8: Remove the Notion edition code

**Files:**
- `newsletter/sync.py` (delete `sync_editions` and its uses)
- `newsletter/render.py` (delete it once `import_notion_editions` is gone; the import command goes too)
- `newsletter/models.py` (drop `notion_page_id`, `notion_url`, `notion_status`, `content_hash`, `missing_in_notion` and `UnmatchedNotionRow`; migration `0009`)
- `newsletter/admin.py` (Edition read-only, dashboard back to the default, remove the workflow card), and delete `templates/admin/workflow_*.html`, `edition_workflow.html` and the custom `index.html` contents
- `newsletter/views.py` (removed; its logic now lives in the app)
- `config/settings.py` (`NOTION_NEWSLETTERS_DB`), `.env.example`
- `README.md`, `notion-schema.md`
- the tests for all of these

Steps:
- [ ] Run `grep -rn "notion_page_id\|sync_editions\|render\.\|UnmatchedNotionRow\|NOTION_NEWSLETTERS_DB" newsletter config` and expect matches only for `Article.notion_page_id` and `Client.notion_page_id`.
- [ ] Run `uv run pytest -q` and expect everything to pass. Run `manage.py makemigrations --check` and expect no changes.
- [ ] Update the README: run order (migrate, `import_notion_editions`, then deploy Task 8), and the new app URL.
