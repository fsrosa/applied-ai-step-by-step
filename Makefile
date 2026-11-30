.PHONY: help contract-gen contract-lint contract-check

CONTRACT := uv run --project contract

-include infra/infra.mk
-include lab/lab.mk
-include site/site.mk

help: ## list targets
	@grep -hE '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-16s %s\n", $$1, $$2}'

contract/node_modules: contract/package.json contract/package-lock.json
	npm --prefix contract ci
	@touch $@

contract-gen: contract/node_modules ## regenerate JSON Schema + TypeScript types from the models
	$(CONTRACT) lesson-contract schema --out contract/schema
	npm --prefix contract run gen:ts

contract-lint: ## ruff + mypy on contract/
	cd contract && uv run ruff check . && uv run ruff format --check . && uv run mypy

contract-check: contract/node_modules ## CI gate: tests, lint, lessons, stale schema or TS
	$(CONTRACT) pytest -q contract/tests
	$(MAKE) contract-lint
	$(CONTRACT) lesson-contract check --lessons lessons --schema contract/schema
	$(MAKE) contract-gen
	npm --prefix contract run typecheck
	git diff --exit-code -- contract/schema contract/ts
