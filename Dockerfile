FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 PATH="/app/.venv/bin:$PATH" DATA_DIR=/data HOME=/data/home UV_PYTHON_DOWNLOADS=never

RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates rsync sqlite3 \
    && curl -fsSL https://deb.nodesource.com/setup_lts.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && npm install -g @anthropic-ai/claude-code@2.1.332 @notionhq/notion-mcp-server@2.6.1 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.10.9 /uv /usr/local/bin/uv

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY . .
RUN DJANGO_SECRET_KEY=build python manage.py collectstatic --noinput

# /app/data/tmp: collect's scratch file (claude may only Write under ./data/tmp); not on the volume
RUN useradd -m -d /data/home app && mkdir -p /data/backups /app/data/tmp && chown -R app:app /data /app/data
USER app
ENTRYPOINT ["/app/deploy/entrypoint.sh"]
