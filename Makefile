.PHONY: up down logs build test test-docker lint format migrate revision

up:
	docker compose up -d --build

down:
	docker compose down

logs:
	docker compose logs -f api

build:
	docker compose build

test:
	pytest

test-docker:
	docker compose --profile test run --rm --build tests

lint:
	ruff check .
	ruff format --check .

format:
	ruff check --fix .
	ruff format .

migrate:
	alembic upgrade head

revision:
	alembic revision --autogenerate -m "$(m)"
