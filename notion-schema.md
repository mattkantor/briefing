# Notion structure

Everything lives under the **NewsBot** page:
https://app.notion.com/p/41ec10dcabba809084b8e30f7e6d4dde

```
NewsBot
├── Becht                    (client page)
│   ├── Profile              (copied from the app's Client settings; don't edit here)
│   ├── Refining AI & Digital Articles      (articles database)
│   └── (old format: draft subpages, e.g. Newsletter — 2026-11-23)
├── Newsletters              (database, one row per edition)
├── Mosaic
│   └── AI in Agency Production Articles
└── PerformLine: Digital Media Compliance Articles
    └── Compliance Articles
```

A client is a page under NewsBot that contains an articles database. The Newsletters database is not a client and must be ignored. Add clients in the app (+ Add a client), not here: it creates the client page under NewsBot with its Profile, and creates the articles database ("<name> Articles") once the profile has a "- Topics:" line, using the topics plus "Other" as the Category options. New topics added to that line later are added to the Categories; remove a Category in Notion.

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
- **Shared** — it has been used in a sent newsletter. Set by Django when the letter is sent. Never covered again.

Rows you don't want simply stay `New`; they are never re-added because their Link is already present.

## Newsletters database (no longer used)

Editions moved to Django: the letter, theme, intro, signoff, subject, preview and approval live in the app. The old Newsletters database can be archived; nothing reads or writes it. Django still writes one thing to Notion: an article's Status (Reviewed when you tick it in the app, New when you untick or re-pick, Shared when a letter linking to it is sent).

## Client profile (optional text on the client page)

The skills take the client's topics from the Category options and the industry from the page and database titles. The Profile section above the database sharpens results. It is edited in the app (Client settings → Profile) and copied here on every save, replacing the blocks between the "Profile" heading and the database; edits made in Notion are overwritten. Lines starting "- " become bullets. It looks like this:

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
