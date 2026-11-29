# Newsletter

Django + Huey newsletter app. Local on the Mac, Docker on a DigitalOcean Droplet.

## .env

`cp .env.example .env && chmod 600 .env`, then fill in:

- `DJANGO_SECRET_KEY`: Django secret (any long random string). Not needed locally when `DEBUG=true`.
- `DEBUG`: `true` locally (admin login needs it over plain http: secure cookies are on otherwise). Leave unset on the Droplet.
- `NOTION_TOKEN`: Notion integration token, used by Django and by the Notion MCP server.
- `ANTHROPIC_API_KEY`: for the `claude` CLI that runs collect and draft.
- `PERPLEXITY_API_KEY`: for the collect search script.
- `POSTMARK_SERVER_TOKEN`, `FROM_EMAIL`, `FROM_NAME`: sending (sender verified in Postmark).
- `POSTMARK_TEMPLATE`: alias of the Briefing template (default `next-version-briefing`). `BRIEFING_LOGO_URL`, `BRIEFING_LINKEDIN_URL`, `BRIEFING_BOOKING_URL`, `BRIEFING_MAILING_ADDRESS`: the template's header and footer.
- `TEST_TO`: the only address `send_test` sends to.
- `SEND_ENABLED`: `true` to send real editions. Leave unset until the go-live gate below.
- `ALLOWED_HOSTS`, `ADMIN_HOST`: Droplet only (the admin hostname).
- `SENTRY_DSN`: error reporting to the Sentry project `briefing` (beets-working). Unset = Sentry off.
- `DATA_DIR`: leave unset (local `./data`, `/data` in Docker).

## Local

    uv sync
    npm install -g @anthropic-ai/claude-code@2.1.332 @notionhq/notion-mcp-server@2.6.1   # .mcp.json runs notion-mcp-server
    uv run python manage.py migrate
    uv run python manage.py createsuperuser

Two processes, two terminals:

    uv run python manage.py runserver                     # the app at http://localhost:8000/ (admin at /admin/)
    uv run python manage.py run_huey -w 4 -k thread -f    # worker; -f clears locks left by a killed run

Tests: `uv run pytest`

## Deploy

1. Create a Droplet. Firewall: allow only 22, 80, 443. Add a DNS A record for the admin host pointing at it.
2. `git clone` the repo on the Droplet and `cd` into it.
3. Create `.env` (`chmod 600 .env`) with the keys above, `ADMIN_HOST=<admin host>`, `ALLOWED_HOSTS=<admin host>`, and `DEBUG` unset.
4. `docker compose up -d --build` (web runs migrations on start; the worker runs `run_huey -w 4 -k thread -f`).
5. `docker compose exec web python manage.py createsuperuser`

Redeploy: `git pull && make rebuild` (tags the Sentry release with the commit)

### Notion

- Share the NewsBot page with the integration.
- Each client page has an articles database (see notion-schema.md). Editions no longer live in Notion: they are written, tested, approved and sent in the app at `/`. The old Newsletters database is unused and can be archived.

### The app

`/` opens the month's issue for the first client with something to do. Pick a month at the top and a client on the left. Each issue page has the letter (autosaved), a checklist with the next step and its buttons (Draft now, Send test, Mark test good, Approve, Redraft, Re-pick), and an Articles tab whose ticks set Reviewed in Notion. Nothing sends until you press Approve; any edit to the letter, subject or preview unapproves it. Past editions, recipients, client settings and Activity (runs, failed deliveries) are in the same app. The Django admin stays for users and as a read-only fallback.

### Go-live gate

Do these in order. Switch over only when all pass.

- [ ] `docker compose exec worker claude mcp list` shows notion connected.
- [ ] `docker compose exec worker python manage.py collect` succeeds.
- [ ] `docker compose exec worker python manage.py draft "<client>"` succeeds.
- [ ] `docker compose exec worker python manage.py send_test <edition id>` arrives at `TEST_TO`.
- [ ] Switch off the desktop scheduled tasks, then set `SEND_ENABLED=true` and `docker compose up -d`.
