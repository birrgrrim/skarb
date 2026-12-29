.PHONY: setup dev format check test build api-types

setup: ## Install dependencies and git hooks
	cd backend && uv sync
	cd frontend && npm ci
	backend/.venv/bin/pre-commit install

dev: ## Run the API on :42011 and the UI on :42012
	scripts/dev.sh

format:
	cd backend && uv run ruff check --fix . && uv run ruff format .

check: ## Lint and type-check everything
	cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy
	cd frontend && npm run check

test:
	cd backend && uv run pytest
	cd frontend && npm test

build:
	cd frontend && npm run build

api-types: ## Regenerate frontend API types from the backend schema
	cd backend && uv run python -m skarb.openapi > ../frontend/openapi.json
	cd frontend && npm run api-types
