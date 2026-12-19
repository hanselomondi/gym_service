# Frontend tasks. Run `make help` for the list.
# Formatting is Prettier's job (with Tailwind class sorting); ESLint checks code
# quality only, with its stylistic rules turned off by eslint-config-prettier.

NPM ?= npm

.DEFAULT_GOAL := help
.PHONY: help install format lint typecheck test coverage e2e check

help: ## Show available commands
	@grep -hE '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "}; {printf "  \033[36m%-10s\033[0m %s\n", $$1, $$2}'

install: ## Install dependencies from package-lock.json
	$(NPM) ci

format: ## Apply ESLint auto-fixes, then format with Prettier
	$(NPM) run --silent lint:fix
	$(NPM) run --silent format

lint: ## Check ESLint rules and Prettier formatting, then type-check; changes nothing
	$(NPM) run --silent lint
	$(NPM) run --silent format:check
	$(MAKE) --no-print-directory typecheck

typecheck: ## Type-check with tsc
	$(NPM) run --silent typecheck

test: ## Run component and unit tests (Vitest)
	$(NPM) run --silent test

coverage: ## Run unit tests and fail below 100% coverage of src/lib and src/components
	$(NPM) run --silent test:coverage

e2e: ## Run end-to-end tests (Playwright) against a running stack; see playwright.config.ts
	npx playwright test

check: lint coverage ## Everything CI runs locally: lint, types and unit tests with coverage
