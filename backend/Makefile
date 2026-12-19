# Backend tasks. Run `make help` for the list.
# Every tool runs through uv, so it uses the locked versions in uv.lock.

UV  ?= uv
RUN := $(UV) run

.DEFAULT_GOAL := help
.PHONY: help install format lint typecheck test coverage check

help: ## Show available commands
	@grep -hE '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "}; {printf "  \033[36m%-10s\033[0m %s\n", $$1, $$2}'

install: ## Install dependencies (including dev tools) from uv.lock
	$(UV) sync

format: ## Format code and apply safe lint fixes (ruff)
	$(RUN) ruff check --fix .
	$(RUN) ruff format .

lint: ## Check lint rules and formatting, then type-check; changes nothing
	$(RUN) ruff check .
	$(RUN) ruff format --check .
	$(MAKE) --no-print-directory typecheck

typecheck: ## Type-check with mypy
	$(RUN) mypy .

test: ## Run the test suite (needs Postgres: docker compose up -d db)
	$(RUN) pytest

coverage: ## Run the tests and fail below 100% coverage, listing uncovered lines
	$(RUN) pytest --cov --cov-report=term

check: lint coverage ## Everything CI runs locally: lint, types and tests with coverage
