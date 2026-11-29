# Notion structure

Everything lives under the **NewsBot** page:
https://app.notion.com/p/41ec10dcabba809084b8e30f7e6d4dde

```
NewsBot
├── Becht                    (client page)
│   ├── Profile              (text on the page, optional)
│   ├── Refining AI & Digital Articles      (articles database)
│   └── (old format: draft subpages, e.g. Newsletter — 2026-11-23)
├── Newsletters              (database, one row per edition)
├── Mosaic
│   └── AI in Agency Production Articles
└── PerformLine: Digital Media Compliance Articles
    └── Compliance Articles
```

A client is a page under NewsBot that contains an articles database. The Newsletters database is not a client and must be ignored. Adding a client means adding a page with a copy of the articles database.

## Articles database (one per client)

| Property | Type | Used for |
|---|---|---|
| Title | Title | Headline, or first ~80 characters of an X post |
| Link | URL | The article or post. Also the key for "already seen" |
| Source | Text | Publication name, or `X — @handle` |
| Summary | Text | One or two sentences: what happened |
| Published | Date | |
| Category | Select | The client's topics. Options differ per client |
| Status | Select | `New` → `Reviewed` → `Shared` |
| Added | Created time | Automatic |

### What Status means

- **New** — collected, waiting for you.
- **Reviewed** — you approved it for the next newsletter. This is the "tick".
- **Shared** — it has been used in a newsletter. Set by the draft skill. Never covered again.

Rows you don't want simply stay `New`; they are never re-added because their Link is already present.

## Newsletters database

One database under NewsBot, one row per monthly issue (sent the first Tuesday of the month). Django creates the row as **Planning** at the first weekly collect after the previous issue, and refreshes its Theme ideas after every collect. Fill in Theme, Intro and Signoff any time before the draft runs (08:00 the Friday before the send). Leave the page body empty until then: the page body is the letter (welcome paragraph first), without the "Subject:" line. Draft subpages under client pages are the old format: kept, but no longer created.

| Property | Type | Written by |
|---|---|---|
| Title | title | Django (`Newsletter · December 2026`) |
| Client | select (one option per client) | Django |
| Send at | date | Django (mirror of the Edition's send_at, so Matt can see it) |
| Theme ideas | text | Django, after each weekly collect: 2–3 suggested themes with what's trending |
| Theme | text | Matt (optional). The draft builds the letter around it; empty = Claude picks |
| Intro | text | Matt (optional). Put at the top of the letter word for word; blank line between paragraphs. Empty = Claude writes the welcome |
| Signoff | text | Matt (optional). Put at the end of the letter word for word, by Django after the draft; blank line between paragraphs. Empty = Claude writes the sign-off |
| Subject | text | draft skill; Matt may edit |
| Preview text | text | draft skill; Matt may edit. The inbox preview line next to the subject |
| Status | select: Planning, Drafting, Draft, Approved, Sent, Failed | Django sets Planning, Drafting, Draft, Sent, Failed; Matt sets Approved |
| Sent at | date | Django |
| Send error | text | Django |

The send time is changed in Django admin only. The Notion integration needs access to this database and to each client's articles database.

## Client profile (optional text on the client page)

The skills take the client's topics from the Category options and the industry from the page and database titles. To sharpen results, add a section like this above the database:

```
## Profile
Industry: oil refining and petrochemicals
Audience: refinery engineers and operations leaders
Journals: hydrocarbonprocessing.com, ogj.com
Blocked domains: example.com
```

Journals are domains Perplexity should search specifically (max 20).

## Who writes rows

- The Claude collect skill (news, periodicals, trade journals via Perplexity).
- "OG Researcher", a Grok bot that adds rows to the client databases directly, at any time.
- The user, by hand.

Notion cannot enforce unique Links, so every writer must check the existing Links before adding a row.

## Dashboard workflow

In the 7 days before a send, the admin dashboard shows a checklist per client (worked out from this database, the articles and the test emails). Its buttons:

- **Draft now**: draft this edition immediately (after a Re-pick, or to draft before Friday). The Friday draft then skips it.
- **Send test** / **Mark test good**: a test to `TEST_TO`. A test counts only while the letter, Subject and Preview text are unchanged.
- **Redraft**: same articles, new letter. **Re-pick articles**: this edition's articles go back to New; pick again, then Draft now. Both clear the page body, Subject and Preview text, set Status back to Planning, and keep Theme, Intro and Signoff. Older Shared articles are never touched.
