# Edition workflow checklist: design

## Why

Every month, for every client, Matt walks each edition through the same steps: theme, intro, signoff, article picks, draft, test, check, approve. Today he holds the sequence in his head. He wants the admin dashboard to show, for each client's next edition, which steps are done and which comes next, starting 7 days before the send (first Tuesday). He also wants a way to start over with *this edition's* articles without touching the client's other articles.

## Goals

- In the 7 days before a client's send, the dashboard row for that client becomes a checklist, with the next step highlighted.
- Done/not-done is **worked out from existing state** wherever possible (Notion properties, article statuses, runs, deliveries), so it can't drift from what Matt actually did in Notion.
- Buttons on the dashboard for the steps Django can do: **Send test**, **Mark test good**, **Draft now**, **Redraft**, **Re-pick articles**.
- A per-edition **Signoff**, written by Matt like the Intro.

## Non-goals

- No manual "stage" field. The stage is derived from state.
- Approval stays in Notion (Status = Approved). The dashboard shows it but doesn't set it.
- No change to the weekly collect, theme ideas, or the scheduled Friday draft.
- No notifications or emails to Matt.

## Anti-goals

- A reset must never touch articles outside this edition's working set. Older Shared articles stay Shared so they still can't be repeated.
- A reset or redraft must never act on an edition that is sending or sent.
- The checklist must never claim a step is done when Notion says otherwise.

## Approaches considered

- **A. Derived checklist on the existing Unfold dashboard (picked).** Steps are computed from data that's already synced. The only new facts stored are when a test was sent, when Matt marked it good, and a fingerprint of the email at test time. Buttons are small admin POST views. Picked because it can't go stale and builds on `dashboard_callback`.
- **B. A stage field Matt moves forward by hand.** Simple, but it goes stale the moment he edits in Notion and forgets to update it, which is the problem being solved.
- **C. Checkboxes on the Newsletters database in Notion.** Close to where he writes, but Notion can't trigger Django, so the buttons would still live in the admin and he'd work in two places.

## Design

### The working set

An edition's working set = `edition.articles` (the articles its letter links to, already filled in by `sync_editions` from the page body) **plus** the client's articles currently `Reviewed`. Nothing else.

### Checklist steps (in order)

| Step | Done when | Source |
|---|---|---|
| Theme | `edition.theme` not blank | Notion, already mirrored |
| Intro | `edition.intro` not blank | Notion, already mirrored |
| Signoff | `edition.signoff` not blank | new Notion text property `Signoff`, mirrored by sync |
| Articles picked | client has ≥1 Reviewed article, or the edition is drafted | `Article.notion_status` |
| Recipients | client has ≥1 active recipient | `Recipient` |
| Drafted | `edition.status == awaiting_approval` | existing |
| Test sent | `edition.test_sent_at` set **and** `edition.test_hash == edition.content_hash` (the email hasn't changed since the test) | new fields |
| Test good | `edition.test_ok_at` set and ≥ `test_sent_at` | new field |
| Approved | `edition.notion_status == "Approved"` | already mirrored |
| Sent | `status in (sent, partial)`; shows delivered / failed / bounced counts | `Delivery`, `Event` |

Theme, Intro and Signoff are optional (empty = Claude writes it). They show as "Empty" in a neutral colour, not as blocking. The **next step** is the first required step not done: Articles picked → Recipients → Drafted → Test sent → Test good → Approved → Sent.

A draft failure (`draft_failed`) shows on the Drafted step in red, with a link to the run.

**Which edition the row shows (builder's call):** in order, (1) an unsent edition whose `send_at` has passed (overdue, e.g. approved late; `send_due` will still send it), (2) an edition sent in the last 7 days, with its delivery counts, (3) the edition for the next send, else the open Planning row (today's logic).

Outside the 7-day window the row looks as it does today. Inside it (`send_at - now <= 7 days`) the row expands into the checklist.

### Buttons

Each one is an admin POST view (staff only, CSRF), redirecting back to the dashboard with a message.

- **Send test**: the logic of `send_test` moved into `sending.send_test(edition)`, which the command and the button both call. On success it sets `test_sent_at = now`, `test_hash` = sha256 of (rendered html, subject, preview text), and clears `test_ok_at`. Shown once drafted.

  *Why a hash, not Notion's `last_edited_time` (builder's call):* that timestamp moves on any edit, including setting Status = Approved or changing Theme, so approving would always undo "Test sent". Only a change to what the reader gets should count. `sync_editions` already fetches the body blocks every 15 minutes; it also renders them and stores `content_hash` the same way (skipped for frozen editions). A change to the body, Subject or Preview text after the test shows "Edited since test, send again".
- **Mark test good**: sets `test_ok_at = now`. Shown once a test was sent.
- **Draft now**: enqueues a Huey task that runs `harness.draft_client(client, edition)` for *this* edition (new optional argument; `planning_edition` is bypassed, so a reset never drafts next month's row by mistake) under the existing `draft` lock. Shown when the edition is `planning` or `draft_failed` and there are Reviewed articles. Needed after a Re-pick, because the Friday draft has already run that month, and handy for drafting early.

  *Scheduler guard (builder's call):* `draft_due` returns False when the client's edition for the next send is already past `planning`/`draft_failed`. Otherwise a Wednesday Draft now would be followed by the Friday run moving on and drafting next month's edition. An edition reset to `planning` before Friday still gets the Friday draft, which is fine.
- **Redraft**: same picks, new letter. Working-set articles go to `Reviewed` in Notion. Then clear the letter (below) and enqueue Draft now.
- **Re-pick articles**: working-set articles go to `New` in Notion. Then clear the letter. Matt picks again in Notion and presses Draft now.

Redraft and Re-pick are shown once drafted (or draft_failed) and before sending.

### Clearing the letter (shared by Redraft and Re-pick)

1. Claim the edition: `Edition.objects.filter(pk, status__in=(awaiting_approval, draft_failed)).update(status="planning")`. If 0 rows, refuse ("already sending or sent"). This is the same claim pattern `send_due` uses, so the two can't both win.
2. Update each working-set article's Status in Notion (and in the local mirror).
3. Delete the page's body blocks in Notion (new `notion.delete_block`).
4. Set Notion Status = Planning; clear Subject, Preview text and Send error. Keep Theme, Intro and Signoff.
5. Clear `edition.articles`, `subject`, `preview_text`, `html`, `text`, `test_sent_at`, `test_ok_at`.

Order matters: the claim happens first, so an edition Matt already Approved can't be sent halfway through a reset. Once Notion Status is Planning, `send_due` skips it.

### Signoff

- New Notion text property `Signoff` on the Newsletters database. New `Edition.signoff` field, mirrored by `sync_editions` like `intro`.
- When it's filled, `draft_client` passes it to the prompt. Claude writes no sign-off, and after a successful run Django appends Matt's signoff paragraphs at the end of the page, the same way it writes the Intro at the top. When it's empty, the skill's current sign-off from `author.md` is used.
- `planning_edition` carries Signoff over from a failed draft, like Theme and Intro.
- Update `notion-schema.md`, `prompts/draft.md`, the draft skill and the README's Notion setup list.

### Data changes

`Edition`: add `signoff` (TextField), `test_sent_at` and `test_ok_at` (DateTimeField, null), `test_hash` and `content_hash` (CharField 64, blank). One migration. Clearing the letter also clears both hashes.

## Constraints

- Existing patterns: Unfold dashboard via `dashboard_callback`, Huey tasks with `lock_task`, Notion via `newsletter/notion.py` (httpx), write-by-filter for races with `send_due`.
- Notion rate limits: a reset touches maybe 5–15 articles plus ~30–60 block deletes. Run it synchronously in the request. If that turns out to be too slow, move it to a Huey task.

## Left to the builder

- Exact template markup for the expanded row (keep within Unfold components).
- Button placement and wording inside the row.
- Whether to show checklist data on the Edition change page as well (nice to have, not required).
