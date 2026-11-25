# Newsletter

Local Django + Huey newsletter app.

## Run

    uv sync
    cp .env.example .env && chmod 600 .env   # .env must be chmod 600
    uv run python manage.py migrate
    uv run python manage.py runserver        # admin at /admin/
    uv run python manage.py run_huey         # worker, separate terminal

Tests: `uv run pytest`
