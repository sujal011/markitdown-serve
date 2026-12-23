.PHONY: install dev lint format typecheck test docker-build up down logs

install:
	uv sync --frozen --no-dev --extra full

dev:
	uv sync --extra dev --extra full

lint:
	uv run ruff check markitdown_serve tests

format:
	uv run ruff format markitdown_serve tests

typecheck:
	uv run mypy markitdown_serve

test:
	uv run pytest -v

docker-build:
	docker build -f Containerfile -t markitdown-serve:local .

up:
	docker compose -f docker-compose.yml -f docker-compose.build.yml up -d --build

down:
	docker compose down

logs:
	docker compose logs -f
