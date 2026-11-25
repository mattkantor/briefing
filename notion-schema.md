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

One database under NewsBot. Django creates each row before drafting starts. The page body is the letter (welcome paragraph first), without the "Subject:" line. Draft subpages under client pages are the old format: kept, but no longer created.

| Property | Type | Written by |
|---|---|---|
| Title | title | Django (`Newsletter · YYYY-MM-DD`) |
| Client | select (one option per client) | Django |
| Send at | date | Django (mirror of the Edition's send_at, so Matt can see it) |
| Subject | text | draft skill; Matt may edit |
| Status | select: Drafting, Draft, Approved, Sent, Failed | Django sets Drafting, Draft, Sent, Failed; Matt sets Approved |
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
