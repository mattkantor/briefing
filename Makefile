.DEFAULT_GOAL := help
.PHONY: help install test run huey migrate migrations shell superuser collect draft sync \
        build rebuild up down restart logs ps

MANAGE := uv run python manage.py

help:  ## List targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'

# --- local ---
install:  ## uv sync + migrate
	uv sync
	$(MANAGE) migrate

test:  ## Run tests (ARGS="-k foo" to filter)
	uv run pytest $(ARGS)

run:  ## Django dev server on :8000
	$(MANAGE) runserver

huey:  ## Huey worker (-f clears locks from a killed run)
	$(MANAGE) run_huey -w 4 -k thread -f

migrate:  ## Apply migrations
	$(MANAGE) migrate

migrations:  ## Make migrations
	$(MANAGE) makemigrations

shell:  ## Django shell
	$(MANAGE) shell

superuser:  ## Create admin user
	$(MANAGE) createsuperuser

collect:  ## Run collect
	$(MANAGE) collect

draft:  ## Draft for a client: make draft CLIENT="name"
	$(MANAGE) draft "$(CLIENT)"

sync:  ## Pull articles and editions from Notion now (the worker does it every 15 min)
	$(MANAGE) shell -c "from newsletter import sync; sync.sync_all()"

# --- docker ---
build:  ## Build images
	docker compose build

rebuild:  ## Rebuild and restart containers (tags the Sentry release with the git commit)
	SENTRY_RELEASE=$$(git rev-parse --short HEAD) docker compose up -d --build

up:  ## Start containers
	docker compose up -d

down:  ## Stop containers
	docker compose down

restart:  ## Restart containers
	docker compose restart

logs:  ## Follow logs (SVC=worker for one service)
	docker compose logs -f $(SVC)

ps:  ## Container status
	docker compose ps
