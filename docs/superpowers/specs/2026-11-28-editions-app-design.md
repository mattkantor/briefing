# Editions app: design

## Why

Matt runs a monthly newsletter for each client. Editions live in Notion today and are synced into Django. That syncing has caused real problems: 15-minute lag, deleted pages Django didn't know about, missing properties, and a lot of code that exists only to keep two copies in step (frozen snapshots, a fingerprint, claim races, the edition-deleted check). Matt doesn't want syncing for its own sake, and finds one app easier to run than an app plus a second system.

He also wants a proper tool rather than the Django admin: slick, with the workflow easy to follow, grouped by how he works instead of one page per model. He works **one client at a time, within a month**. Most of his time goes into the letter, so the editor matters most.

## Goals

- **Editions live in Django only.** Draft, edit, test, approve and send all happen in the app. No Notion reads or writes for editions.
- **A client-focused workspace.** A month picker at the top. A sidebar of clients, each showing its next step for that month. One page per client per month for its issue.
- **Editor first.** The letter sits in the middle: Subject, Preview text, and a formatting editor with bold, italic, links, headings, lists, quotes, a **callout** block, and **images by URL**. A Write/Preview toggle shows the email in the real Briefing template.
- **The checklist and buttons in a right-hand column**, with the same steps as today's dashboard, plus an **Articles** tab for ticking articles.
- **Cover what the admin covers today:** clients, recipients, articles (read and tick), editions, deliveries and opens/clicks, runs.

## Non-goals

- **Articles stay in Notion.** Collect, the Grok bot and Matt keep writing there. Django keeps syncing articles and writes back only the Status tick.
- No image uploads. An image is a URL Matt pastes.
- No React and no JavaScript build step.
- Users and Groups stay in the Django admin. The admin stays as a fallback for setup.
- No version history for letters.

## Anti-goals

- **Nothing sends without an explicit Approve in the app.** Approval is cleared whenever the letter changes.
- **Matt's edits are never lost silently.** The editor autosaves. Redraft and Re-pick ask for confirmation before replacing the letter.
- Email clients get only HTML that is cleaned and inline-styled, never raw editor output.
- Re-pick and Redraft still touch only this edition's working set of articles.

## Approaches considered

**Where editions live**
- **Django only (picked).** Removes the edition sync and everything built around it. The editor only makes sense if the letter lives where it's edited.
- Keep editions in Notion and build the UI first. Quicker, but the syncing stays, and the edition screen would be rebuilt later.

**Layout**
- **By client (picked)**, with the month picker. Matches working one client at a time.
- By job (a "This month" board, then Editions, Clients and Activity). Rejected.

**Issue page**
- **Editor first, with the checklist in a right-hand column (picked).**
- Guided steps with one step per screen. Rejected; the editor is where the time goes.

**Editor**
- **TipTap, storing HTML (picked).** A strong editor. Image-by-URL is a built-in extension, and the callout is a small custom node. Claude can write plain HTML for the draft. No build step.
- Editor.js, storing JSON blocks. Weaker inline formatting, plugins of mixed quality, and Claude would have to write its JSON format.
- Markdown with a toolbar. Not slick, and callouts would need special syntax.

**Front end**
- **Django templates + htmx + Tailwind from CDN (picked).**
- React. A second app, build tooling and an API layer, for one user and about five screens.

## Design

### Pages (all staff-only; the Django login stays)

```
Newsletter | Dec 2026 ▾ | Activity | Settings ↗ (Django admin)
┌──────────┬───────────────────────────────┬──────────────────────┐
│ Clients  │ Becht · December · 3 days out │ Checklist | Articles │
│ ▸ Becht  │ [This issue] Past · Recipients · Client settings    │
│   → test │ Subject [....................]│ ✓ Theme              │
│ Mosaic   │ Preview [....................]│ ✓ Intro              │
│   → pick │ B I 🔗 H2 • 1. ❝ ▣ 🖼  Write|Preview                │
│ PerfLine │ ┌───────────────────────────┐ │ → Send test [Send]   │
│   → draft│ │ letter                    │ │ ○ Test good          │
│ + Client │ └───────────────────────────┘ │ ○ Approve            │
└──────────┴───────────────────────────────┴──────────────────────┘
```

- **`/`** redirects to the current month and the first client whose next step isn't done.
- **`/<yyyy-mm>/<client>/`**: the issue page above. The tabs inside the client are:
  - **This issue**: the editor, plus the right-hand column with **Checklist** and **Articles**.
  - **Past editions**: a list with send date, subject, delivered / failed / bounced / opened / clicked counts. Opening one shows the sent letter read-only, with one row per recipient (status, opened, clicked).
  - **Recipients**: an editable table (name, email, reader notes, active). Add, edit and deactivate in place with htmx. Recipients with deliveries can't be deleted, as today.
  - **Client settings**: name, send weekday and time, Notion page and articles database ids, Notion option, active.
- **`+ Client`** in the sidebar creates a client.
- **Activity**: runs (collect, draft, themes) with their output, and recent failed deliveries and bounces across all clients.
- **Month picker**: a month is the month of an edition's `send_at`. The picker lists months that have editions, plus the next send's month.
- **Sidebar badge per client:** the label of its next checklist step for the chosen month, from the existing `workflow.steps`.

### The right-hand column

**Checklist tab.** These steps, in order:
1. **Theme**, **Intro**, **Signoff**: inline text boxes, optional. Below Theme sit the **Theme ideas** from the weekly collect, now stored on the edition. Once the letter is drafted, Intro and Signoff are part of the letter, and the boxes collapse to "in the letter".
2. **Articles picked**
3. **Recipients**
4. **Drafted**
5. **Test sent**: fresh only while the subject, preview text and letter are unchanged since the test.
6. **Test looks good**
7. **Approved**: a new **Approve** button, enabled once drafted. It records `approved_at`. **Unapprove** appears once approved.
8. **Sent**

The buttons are Draft now, Send test, Mark good, Approve / Unapprove, Redraft and Re-pick, with the same rules as today.

**Articles tab.**
- It lists this edition's working set, followed by the client's New articles from the last 35 days (the same window as `theme_articles`).
- Each row shows the title, source, date and summary, with a link to the article and a tick box. Ticking sets Status = Reviewed in Notion and in the local copy; unticking sets it back to New. It works through htmx and is written immediately.
- The tab refreshes that client's articles from Notion when it opens (`sync_articles(client)`, one query).

### Editor

- **TipTap**, loaded as ES modules from jsdelivr (`+esm`) at pinned versions:
  - StarterKit: paragraph, bold, italic, headings H2 and H3, bullet and ordered lists, blockquote, hard break
  - Link
  - Image, with a URL prompt and no upload
  - a custom **Callout** node, `<div data-callout>` with paragraphs inside
- **Autosave:** about 1.5 seconds after typing stops, the page POSTs subject, preview text and body. A "Saved" / "Saving…" / "Not saved, retry" indicator shows the state. Leaving the page with unsaved changes warns.
- **Preview:** this toggle renders the email exactly as it will be sent, through the Postmark Briefing template:
  - Fetch the template once with `GET /templates/{alias}` and cache it.
  - Render with `POST /templates/validate`, using the same TemplateModel that `briefing_model` builds.
  - The result is shown in an iframe. If Postmark can't be reached, show the cleaned letter on its own, with a note.

### Email HTML (replaces the Notion block renderer)

`newsletter/emailhtml.py`, using the stdlib `html.parser` only:
- `clean(html) -> str`: keeps only `p, br, strong/b, em/i, a[href http(s)/mailto], ul, ol, li, h2, h3, blockquote, img[src https, alt], div[data-callout]`. Other tags are unwrapped (their text kept). Attributes not on the list are dropped. This runs on every save and on the draft's output.
- `to_email(html) -> str`: the cleaned HTML with inline styles:
  - a callout becomes a one-cell table with a light background and a left border,
  - an image gets `max-width:100%; height:auto; display:block`,
  - a blockquote gets a left border and padding.
- `to_text(html) -> str`: the plain-text version. Links read `text (url)` as today, list items get `- `, a callout is set off by blank lines, and an image becomes `[image: alt]`.
- `links(html) -> list[str]`: used for the working set and the Shared marking.

### Draft

- `planning_edition(client)` creates the Edition **in Django only**, as Planning, for the next send. A retry after a failed draft keeps Theme, Intro and Signoff.
- `suggest_themes` writes `edition.theme_ideas`.
- `draft_client`:
  1. Claude gets the same prompt inputs as today.
  2. Claude writes **`data/tmp/letter.html`** (paragraphs, links and the bulleted "other things I saw" list) and **`data/tmp/letter.json`** (`{"subject", "preview"}`). It no longer writes to Notion and **no longer marks articles Shared**.
  3. Django then:
     - checks both files exist and aren't empty,
     - builds the body as Matt's Intro paragraphs, then `clean(letter.html)`, then his Signoff paragraphs,
     - saves body, subject and preview,
     - sets the status to Drafted (`awaiting_approval`),
     - **marks Shared in Notion** the client's articles that the body links to (`links(body)`).

  If any of that fails, the status is Draft failed and the error is saved on the edition.
- Claude's Notion permissions shrink to read-only (search, retrieve, query, get-block-children). It still reads the client page for the Profile.
- The draft skill, `prompts/draft.md`, `template.md` and `notion-schema.md` are updated to match.

### Working set, Redraft and Re-pick

- **Working set:** articles whose links appear in the body, plus the client's Reviewed articles.
- **Reset**, which Redraft and Re-pick share:
  1. Claim the edition (Drafted or Planning → Planning).
  2. Set the working set's Status in Notion, to Reviewed for Redraft or New for Re-pick.
  3. Clear body, subject, preview text, `approved_at`, the test fields and `send_error`.
  4. Keep Theme, Intro and Signoff.

  There are no longer any Notion page edits.
- Draft now and Redraft run in the background worker, as today.

### Test and send

- **`send_test(e)`:** sends `to_email(e.body)` and `to_text(e.body)` from the edition, using the current subject and preview text, with "[TEST] " added to the subject. It records `test_sent_at` and `test_hash = fingerprint(body, subject, preview)`. The test is fresh while `fingerprint(current) == test_hash`, worked out on the spot. `content_hash` goes away.
- **Any save that changes body, subject or preview clears `approved_at`** (and therefore the Approved step).
- **`send_due`:**
  1. Picks editions that are `awaiting_approval`, have `approved_at` set, and have `send_at <= now`.
  2. Claims each one (`awaiting_approval → sending`).
  3. Snapshots `html = to_email(body)` and `text = to_text(body)`, along with subject and preview. The snapshot is what gets sent, and retries resend it.
  4. Delivers as today.

  A send error (empty subject, no recipients) puts the edition back to `awaiting_approval`, clears `approved_at`, and records `send_error`, which is shown in the checklist. Nothing is written to Notion.

### Data changes

- **Edition:**
  - Add `body` (the editable HTML), `theme_ideas`, `approved_at`, `send_error`.
  - `html` and `text` stay as the send snapshot.
  - Remove `notion_page_id`, `notion_url`, `notion_status`, `content_hash`, `missing_in_notion`.
  - A migration copies the subject, preview and theme fields as they are. The three open Planning editions (4, 5, 6) have empty letters, so no letter needs importing.
  - Sent editions 1–2 have their `html` snapshot. Copy it into `body` so they show under Past editions.
- **Delete:**
  - `UnmatchedNotionRow`
  - `sync_editions`
  - the edition parts of `render.py` (the Notion block renderer goes; `emailhtml.py` replaces it)
  - `NOTION_NEWSLETTERS_DB`
  - the admin dashboard checklist and workflow buttons (the app replaces them)
  - `templates/admin/workflow_*`
- **Admin:** Edition becomes read-only. The custom dashboard goes back to Unfold's default with a link to the app.
- **The old Newsletters database in Notion is left as it is,** and the app no longer uses it.

### Static and front-end

- htmx (one pinned script) and Tailwind's CDN script (pinned), loaded in one `base.html`. Small custom JavaScript for the editor lives in `static/app/editor.js`.
- The views live in a new `newsletter/app/` package (views, urls, templates), with URLs mounted at `/`. The admin stays at `/admin/`.

### Decisions from the builder check (Claude's calls; Matt to review)

- **A hand-written letter counts.** The editor is available in Planning too. The first save of a non-empty body in Planning sets the status to Drafted (`awaiting_approval`). Draft now on an edition that already has a body asks "Replace the letter you've written?" first.
- **The editor is read-only while a draft is running** (`drafting`). The page polls and reloads the body when the draft finishes. Autosave never writes during `drafting` or `sending`; the server refuses it.
- **Shared is marked when the letter is sent, not when it's drafted.** At the `send_due` snapshot, the client's articles linked in the sent HTML are set to Shared in Notion. Until then they stay Reviewed. So a link Matt deletes doesn't block that article forever, and one he adds is marked. Consequences:
  - The working set is `links(body)` plus Reviewed, worked out on the spot. The `Edition.articles` M2M is set from the snapshot at send time, as the record of what went out.
  - Reset no longer needs to change Shared back.
  - In the Articles tab, a Shared article shows "used in <month>" and can't be ticked.
- **No rolling forward.** An edition belongs to the month of its `send_at`. A Planning edition whose send passes without a letter shows in Past editions as "not sent", with nothing moved silently to next month.
  - Opening `/<yyyy-mm>/<client>/` where no edition exists shows a **Start this issue** button, which creates the Planning edition for that month's send.
  - The weekly collect creates (or reuses) the edition for the client's next send to hold its theme ideas, as today.
  - The month list is the months that have editions, plus the next send's month.
- **Intro and Signoff stay editable after the draft.** They're the source used when the letter is rebuilt. Redraft's confirmation says: "Intro and Signoff come from their boxes; edits to them inside the letter will be replaced."
- **Each Claude run gets its own temp directory** (`data/tmp/<run id>/`). Today collect and draft hold different locks, and each run clears `data/tmp`, so a collect could delete the draft's `letter.html`. The prompt passes the directory; the `Edit(./data/tmp/**)` permission still covers it.

### Cutover: December goes out on the new app (Matt's decision)

The December send date can move later, so there's no deadline. Matt moves it in the app once it's built.
- **Send at is editable on the issue page** (in the header), until sending starts. It no longer has to equal the client's first Tuesday; `send_due` uses the edition's own `send_at`, as today.
- **A one-time management command, `import_notion_editions`**, runs after the migration that adds the new fields and before the Notion edition code is removed. For each edition that still has a `notion_page_id` and a page that isn't in the trash, it reads Theme, Intro, Signoff, Theme ideas, Subject and Preview text. If the page has a body, it converts the blocks with today's `render.render` and saves the HTML as `body` (status unchanged). Editions whose pages are in the trash (1–3) are left as they are. It prints what it imported, and running it twice is harmless.
- **Order of changes:** new fields and the import command first. Then the app pages and the new draft and send paths. Then a migration that drops the Notion edition fields, together with removing `sync_editions`, the Notion block renderer and `UnmatchedNotionRow`. `SEND_ENABLED` stays as it is (off locally), so no step in between can send.

## Constraints

- Single user, staff login.
- Keep the existing patterns: Huey tasks with locks, filter-update claims, the Postmark template send, `harness.run_claude` with a scoped environment.
- The Droplet deploy is unchanged: no npm, and whitenoise serves static files.

## Left to the builder

- Visual design within Tailwind: spacing, colour and typography. It should look polished, not like a default template.
- The exact callout styling, and whether a callout gets a choice of colours. One style is enough.
- Which htmx patterns to use (swap targets, polling while a draft runs).
- How the sidebar and month picker behave on narrow screens.
