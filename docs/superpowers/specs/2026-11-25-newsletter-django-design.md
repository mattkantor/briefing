# Newsletter app: local Django + Huey (design)

Date: 2026-11-25. Revision 3 (hosted on DigitalOcean in Docker). Status: revision 2 approved by Matt
2026-11-25; hosting changes awaiting approval.

## Intent and why

Matt writes advisor letters to the leadership of his current clients (Becht, Mosaic, PerformLine today).
Collecting articles and drafting the letter already work, run by two Claude desktop scheduled tasks
that call the skills in `.claude/skills/`. What's missing is knowledge of the reader. Nothing records
who reads each letter, what they care about, or whether they read it, and nothing sends the letters.

This app makes Django the home of the readers: who they are, notes on how they think, when their
letter goes out, and what they did with it. Django uses that reader context to steer the drafting
skill, sends the approved letter on the date set in Django, and keeps a mirror of the Notion
articles and drafts so the two never drift. Notion stays where content is managed: articles,
drafts, editing and approval.

## Goals

1. Each recipient has a free-text **reader notes** field in Django (psychographics: what they care
   about, how they think, what lands with them). The draft skill writes each client's letter for the
   combined notes of that client's readers.
2. Each letter opens with a short **welcome paragraph**, an email hello in Matt's voice, followed
   by the letter as the skill writes it today.
3. Each edition has a **send date and time** set in Django. It goes out at that time if approved,
   or as soon as it's approved after that.
4. Django keeps a **mirror of Notion**: every article row (with its link) and every newsletter draft,
   with links back to the Notion pages, and which articles each edition used.
5. Huey runs collect and draft on schedule through Claude Code from the command line, replacing the
   two desktop scheduled tasks.
6. Django sends the approved page, word for word, through Postmark, and records each delivery with
   its opens, clicks and bounces, all visible in Django admin.

## Non-goals (this version)

A separate letter or intro per recipient, a structured psychographic model, public sign-up,
referrals, prospect audiences, Postmark webhooks, Kubernetes or App Platform, Django editing articles or
drafts (Notion owns content), writing engagement back to Notion, custom screens beyond Django admin.

## Anti-goals (failures even if it "works")

- Anything is sent that Matt did not set to Approved.
- Anything is sent before its send time.
- A recipient gets the same edition twice.
- The sent text differs from the approved Notion page.
- Recipient email addresses end up in Notion, in a prompt, or in git.
- A reader's notes are revealed, quoted or paraphrased about them in a letter, since every reader at
  that client receives the same letter. Reader notes never go into Notion or git either.
- Django and Notion disagree about which articles or drafts exist, without that showing in admin.

## Constraints

- Runs on one DigitalOcean Droplet in Docker (see Hosting). Drafting runs Claude Code inside the
  container, signed in with an Anthropic API key (usage is billed to the API, not Matt's
  subscription). The claude.ai Notion connector isn't available there; Claude reaches Notion through
  Notion's own MCP server using the same integration token as Django.
- The five voice files the draft skill reads are copied from `/Users/matthewkantor/dev/AI-Second-Brain`
  into the repo under `voice/` (done 2026-11-25), keeping their folder layout. The skill reads only
  those copies, so it works the same locally and on the server. When Matt changes one in
  AI-Second-Brain, he copies it again and commits it.
- The skills in `.claude/skills/` are the source of truth for collecting and drafting. Django calls
  them; it does not reimplement them.
- The existing NewsBot Notion structure stays: one page per client, each with its articles database
  (see `notion-schema.md`). Notion is the source of truth for articles and letter content; Django is
  the source of truth for recipients, reader notes, send times, deliveries and engagement.
- Sending is outward-facing and cannot be undone. It ships switched off.

## Approaches considered

1. **Django reads Notion directly (chosen by Matt).** Django reads and writes Notion through its API
   with an integration token. No AI between approval and send.
2. **Claude fetches the letter for Django.** No Notion token, but an AI sits in the send path.
   Rejected.
3. **Django does everything itself.** Port the skills into Django. Rejected; Matt wants the harness
   and the tuned skill files.

## Design

### Shape

A Django project at the root of `/Users/matthewkantor/dev/newsletter`, next to `.claude/`. One app,
`newsletter`. SQLite (WAL). Huey with its SQLite backend. Two processes: the Django server (admin
only) and the Huey consumer. Managed with `uv`. The folder becomes a git repo, pushed to a private
GitHub repo; `.env`, the database and Huey's files are ignored.

### Hosting

- **One Droplet** (Ubuntu, 2 GB RAM, with DigitalOcean's weekly backups on) running Docker Compose.
  App Platform is ruled out because its disk doesn't persist, which SQLite needs.
- **One image**, built from a `Dockerfile` in the repo. It holds Python, the app, Node, a pinned
  Claude Code and a pinned `@notionhq/notion-mcp-server`. It runs as a non-root user.
- **Three Compose services**:
  - `web`: gunicorn serving Django admin, with static files through whitenoise.
  - `worker`: the Huey consumer. Drafting and collecting run here.
  - `caddy`: HTTPS for admin with an automatic certificate, on a subdomain Matt chooses.
  `web` and `worker` share the image and a `data` volume.
- **The `data` volume** holds `db.sqlite3`, `huey.db` and a nightly SQLite backup (`.backup`, last 14 kept), on top of the Droplet backups.
- **Notion for Claude:** a `.mcp.json` in the repo starts the Notion MCP server with `NOTION_TOKEN`.
  The harness allowlist names its tools instead of the claude.ai connector's.
- **Deploying:** push to GitHub, then on the Droplet `git pull && docker compose up -d --build`.
  `migrate` runs when `web` starts.
- **Access:** the Droplet firewall allows only 22, 80 and 443. SSH is key-only. Admin sits behind
  HTTPS with a strong password.
- **Local:** no Docker on the Mac. It runs as two separate processes, `uv run python manage.py
  runserver` and `uv run python manage.py run_huey`, with the same `.env` keys (data in `./data`).
  Claude Code and the Notion MCP server are the ones installed on the Mac, reading the same
  `.mcp.json`. Docker is used only on the Droplet.

### Data

Owned by Django:

- **Client**: name, Notion client page id, Notion articles database id, the exact Client option
  name used in the Notion Newsletters database, default send weekday and time, active.
- **Recipient**: client, name, email, **reader notes** (free text), active. Unique per (client, email).
- **Edition**: client, Notion page id (unique), Notion URL, title, subject, **send_at**, status
  (`drafting`, `draft_failed`, `awaiting_approval`, `sending`, `sent`, `partial`), articles used,
  html and text (the snapshot taken at send), sent_at.
- **Delivery**: edition, recipient, status (`pending`, `sent`, `failed`), Postmark message id, error,
  sent_at. Unique per (edition, recipient).
- **Event**: delivery, type (`delivered`, `open`, `click`, `bounce`), url, occurred_at, a Postmark
  identifier unique per event so re-fetching never duplicates.
- **Run**: kind (`collect`, `draft`), client, started, finished, exit code, output.

Mirrored from Notion (read-only in Django admin, never written back):

- **Article**: client, Notion page id (unique), Notion URL, title, link, source, summary, category,
  published, Notion status (`New`, `Reviewed`, `Shared`), last synced, missing in Notion (set when a
  row disappears from Notion; Django never deletes it).

An Edition's "articles used" are worked out by Django, not by the AI. At each sync it reads the
links in the draft page and matches them to Article links for that client.

### Notion

One new database, "Newsletters", under the NewsBot page:

| Property | Type | Written by |
|---|---|---|
| Title | title | Django (`Newsletter · YYYY-MM-DD`) |
| Client | select (one option per client) | Django |
| Send at | date | Django (mirror of the Edition's send_at, so Matt can see it) |
| Subject | text | draft skill; Matt may edit |
| Status | select: Drafting, Draft, Approved, Sent, Failed | Django sets Drafting, Draft, Sent, Failed; Matt sets Approved |
| Sent at | date | Django |
| Send error | text | Django |

Django creates the row before drafting starts, so every draft in Notion has an Edition in Django
from its first moment. The page body is the letter (welcome paragraph first), without the "Subject:"
line. The send time is changed in Django admin only; Django updates the Notion property to match.
`notion-schema.md` gains this database. The Notion integration must be given access to it and to
each client's articles database.

### Reader context and the welcome paragraph

For a draft run, Django gathers the active recipients' reader notes for that client and passes them
to the skill as an unnamed list ("Reader 1: …", "Reader 2: …"). It does not pass names or emails.
Readers with empty notes are left out of the list.

The draft skill changes in three places:

1. **Input.** It receives the Notion page id of the row Django created, the client name and the reader
   notes. It writes into that page and sets Subject, instead of creating a subpage.
2. **Readers.** The notes shape what the letter emphasises: which theme, which ideas, which examples,
   how much detail. They never appear in the letter. No reader is described, quoted or singled out.
   With no notes, the skill writes as it does today from the client Profile.
3. **Welcome paragraph.** A new first section in `template.md`: two to four sentences, a personal
   hello from Matt to these readers. It reads like the start of an email to people he knows, not a
   LinkedIn post: no hook line, no one-sentence-per-line layout, no hashtags or calls to action.
   It's written in Matt's voice from the voice files the skill already reads (`voice-fingerprint.md`,
   `voice-sample-notes.md`, the house-style rules), and it leads into this edition's theme in a way
   that fits what these readers care about. Its facts come only from this edition's articles, the
   client Profile and `author.md`. It doesn't invent things Matt has been doing, doesn't sell, and
   doesn't name other clients.

Everything else in the skill stays. The skill still marks used articles Shared in Notion; Django
picks that up at the next sync.

### Scheduled work (Huey)

| Task | When | What |
|---|---|---|
| collect | Monday 08:00 | run `claude -p` with the collect prompt, then sync articles |
| draft | Friday 08:00 | per active client: create Edition + Notion row, run `claude -p` with the draft prompt and reader notes, then sync |
| sync | every 15 minutes | mirror articles and newsletter rows from Notion |
| send due | every 5 minutes | send editions that are approved and due |
| fetch events | hourly | pull opens, clicks, bounces from Postmark for the last 30 days of deliveries |

`manage.py draft <client>` runs one client's draft on demand. It goes through the same path, so a
manual draft is still aligned.

The collect and draft prompts are copied from the two desktop tasks
(`~/.claude/scheduled-tasks/newsletter-collect-weekly/SKILL.md` and `newsletter-draft-weekly/SKILL.md`)
into `prompts/collect.md` and `prompts/draft.md`. Each run is recorded as a Run row with the harness
output. A task lock stops a run starting while the previous one of the same kind is still going.
The harness runs with an explicit allowlist (the Notion tools the skills use, file reads, and running
`perplexity_search.py`), not with permissions bypassed.

**Drafting a client:**
1. Create the Edition (`drafting`, send_at = the client's next default send weekday and time) and
   its Notion row (Status Drafting).
2. Run the skill with that page id, the client name and the reader notes.
3. On success with a non-empty page: Notion Status Draft, Edition `awaiting_approval`, sync. On
   failure or an empty page: Edition `draft_failed`, Notion Failed with the reason in Send error.
   A failed draft can be re-run with `manage.py draft <client>`, which creates a fresh Edition.
   The failed one stays for the record.

Times are Toronto time (`TIME_ZONE`), whatever the server's clock zone. If the worker was down at a
scheduled time (a deploy or restart), the run is not skipped:
an hourly check starts collect if no collect Run has succeeded since Monday 08:00 of the current week,
and draft likewise per client since Friday 08:00. Once the Huey schedule is confirmed working, the
two desktop scheduled tasks are switched off so nothing runs twice. Matt approves that step.

### Sync (keeping Django aligned with Notion)

Each sync, for each active client:
- Query the articles database and upsert every row into Article by Notion page id. Rows no longer
  returned are flagged "missing in Notion", not deleted.
- Query the Newsletters database for the client and update each Edition's title, subject and
  Notion status by page id. For editions not yet sent, recompute "articles used" from the links in
  the page. A Notion row with no Edition (created by hand) is shown in admin as unmatched and is
  never sent.

Admin shows, per client: articles by status with links to Notion and to the article, and editions
with send_at, Notion status, articles used and engagement.

### Sending

Every 5 minutes, for each Edition that is `awaiting_approval` with send_at in the past:

1. Read its Notion row. If Status is not Approved, do nothing. An edition approved before its send
   time waits; one approved after it goes out at the next check.
2. Claim it: a single conditional update from `awaiting_approval` to `sending`. If no row was
   updated, another run has it; stop.
3. Render the page blocks to HTML and plain text. Supported: paragraphs, bold, italic, links,
   bulleted lists. If the client has no active recipients or the page contains any other block type:
   put the Edition back to `awaiting_approval`, set Notion to Failed with the reason in Send error,
   send nothing. Matt fixes the cause and approves again.
4. Store the snapshot on the Edition. From here the snapshot is what gets sent.
5. For each active recipient: create the Delivery `pending`, call Postmark (one message per recipient,
   open and link tracking on), then record the message id and `sent`, or the error and `failed`.
6. All sent: Edition `sent`, Notion Sent with Sent at. Some failed: Edition `partial`, Notion Sent, and
   Send error naming how many failed.

Send-once rules:
- Only `awaiting_approval` editions are ever claimed; setting a Sent row back to Approved does nothing.
- The unique (edition, recipient) Delivery means nobody is handled twice.
- `failed` Deliveries are retried only by an admin action ("retry failed deliveries") using the snapshot.
- A `pending` Delivery (the app died mid-send) is never retried automatically or by that action.

Safety:
- `SEND_ENABLED`, default off. When off, the send task only logs which editions are approved and due,
  and changes nothing.
- `manage.py send_test <edition>` renders the page (any status) and sends it only to `TEST_TO`. It
  creates no records and does not touch Notion.

From address and name are settings. The sender must be verified in Postmark by Matt.

### Tracking

The hourly task pulls opens, clicks and bounces of recent deliveries from Postmark and stores them as
Events. Admin shows, per Edition, each recipient with delivered, opened and clicked, and per recipient,
their history across editions. Opens are a rough signal only.

### Secrets

A `.env` at the project root on the Droplet (and on the Mac for dev), mode 600, ignored by git, and
passed to the containers by Compose: `POSTMARK_SERVER_TOKEN`, `NOTION_TOKEN`, `DJANGO_SECRET_KEY`,
`ANTHROPIC_API_KEY`, `PERPLEXITY_API_KEY`, `ALLOWED_HOSTS`. The Perplexity script reads its key from
the environment when its own `.env` is absent. No secret is baked into the image.

### Tests

- Notion blocks to HTML and text, including an unsupported block failing loudly.
- Nothing sends before send_at; an edition approved early waits; approved late sends at the next check.
- Draft, Drafting, Sent and Failed rows are never sent.
- Running the send task twice sends once (Postmark mocked).
- A `pending` Delivery is not retried; the retry action resends only `failed` ones.
- `SEND_ENABLED` off changes nothing; `send_test` sends only to `TEST_TO` and creates no records.
- The draft prompt contains reader notes but no recipient names or emails.
- Syncing the same Notion data twice changes nothing; a row removed from Notion is flagged, not deleted.
- Articles used are matched from the page's links.
- Fetching the same Postmark events twice stores them once.

## Left to the builder

Library and Python versions (pick a Python that Django supports; the machine default is 3.15), the
exact `claude` flags and allowlist, how reader notes are handed to `claude` (prompt text or a temp
file deleted after the run), the email's HTML styling (plain, like a personal email), admin layouts,
the exact pinned versions of Claude Code and the Notion MCP server.

## Calls made by Claude, not by Matt

- One letter and one welcome paragraph per client, per Matt; reader notes are combined, not per person.
- Reader notes go to the skill unnamed, and the letter must never reveal them.
- The welcome paragraph is an email hello in Matt's voice (from the voice files), not built from
  his LinkedIn posts. Its facts come only from the edition's own sources.
- Django creates the Notion newsletter row before drafting, so drafts and editions can't drift apart.
- Articles are mirrored one way, Notion to Django; Django never edits content.
- Default send time per client, editable per edition in Django admin; Notion shows it read-only.
- Polling Notion every five minutes for approvals; full sync every fifteen.
- Unsupported Notion blocks fail the send instead of being skipped.
- No unsubscribe link in this version, since the recipients are a handful of current clients Matt adds by
  hand. This must be revisited before any wider audience.
- Sending ships switched off, with a send-to-me test command.
- A missed schedule (worker down) runs late instead of skipping the week.
- Hosted on one Droplet with Docker Compose and SQLite on a volume, not App Platform or managed
  Postgres. Move to Postgres only if more than one machine ever has to write.
- Claude Code stays the harness on the server, with an API key and Notion's MCP server. The Claude
  API alone was not chosen, because the skills would have to be ported.
- Voice files are copied into the repo, per Matt, not read from AI-Second-Brain or synced.
- Docker only on the Droplet; locally the web server and worker are separate processes, per Matt.
- If some recipients fail, the rest still get it and the Notion row shows Sent with an error note.
