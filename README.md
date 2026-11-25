# Newsletter

Local Django + Huey newsletter app.

## Run

    uv sync
    npm install -g @notionhq/notion-mcp-server@2.6.1   # one-time; .mcp.json runs this binary
    cp .env.example .env && chmod 600 .env   # .env must be chmod 600
    uv run python manage.py migrate
    uv run python manage.py runserver        # admin at /admin/
    uv run python manage.py run_huey -w 4 -k thread  # worker, separate terminal (4 threads so a long draft doesn't block send/sync)

`.env` needs `DJANGO_SECRET_KEY` (or `DEBUG=true` for local dev), otherwise Django refuses to start.

Tests: `uv run pytest`
