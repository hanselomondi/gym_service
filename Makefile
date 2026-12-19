# Root tasks: run the same command in backend/ and frontend/.
#
#   make format          format both projects
#   make lint            lint, format-check and type-check both projects
#   make backend-test    run one project's target: backend-<target> or frontend-<target>
#
# Run `make help` for the list.

PROJECTS := backend frontend
TARGETS  := install format lint typecheck test coverage check

.DEFAULT_GOAL := help
.PHONY: help $(TARGETS)

help: ## Show available commands
	@echo "Run in both backend/ and frontend/:"
	@grep -hE '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | grep -vE '^(help|release)' | awk 'BEGIN {FS = ":.*## "}; {printf "  \033[36m%-10s\033[0m %s\n", $$1, $$2}'
	@echo "Run in one project: make backend-<target> or make frontend-<target>, e.g. make frontend-format"
	@echo "Start a release: make release"

install: ## Install dependencies
format: ## Format code and apply safe lint fixes
lint: ## Check lint rules, formatting and types; changes nothing
typecheck: ## Type-check only
test: ## Run tests
coverage: ## Run tests and fail below 100% coverage, listing uncovered lines
check: ## Lint, type-check and test with coverage: what CI runs

# Each shared target runs in every project and stops at the first failure.
$(TARGETS):
	@for project in $(PROJECTS); do \
		echo "==> $$project: make $@"; \
		$(MAKE) --no-print-directory -C $$project $@ || exit 1; \
	done

# backend-lint, frontend-format, ...
backend-%:
	$(MAKE) --no-print-directory -C backend $*

frontend-%:
	$(MAKE) --no-print-directory -C frontend $*

.PHONY: release
release: ## Start a release: changelog, version and release branch (see README)
	@./scripts/release
