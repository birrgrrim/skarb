.PHONY: setup password dev demo format check test build api-types release deploy

setup: ## Install dependencies and git hooks
	cd backend && uv sync
	cd frontend && npm ci
	backend/.venv/bin/pre-commit install

password: ## Set the login password and sign out every device
	cd backend && uv run python -m skarb.password

dev: ## Run the API on :42011 and the UI on :42012
	scripts/dev.sh

demo: build ## Run Skarb with invented data on :42013: make demo LANGUAGE=uk
	cd backend && uv run python -m skarb.demo --language $(or $(LANGUAGE),en)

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

release: ## Pack the committed code and the built UI into release/
	deploy/release.sh

deploy: ## Install the current commit on a server: make deploy HOST=name
	deploy/deploy.sh "$(HOST)"
