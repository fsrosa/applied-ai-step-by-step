# Lab targets, included by the root Makefile (`-include lab/lab.mk`).
.PHONY: lab-sync lab-test lab-lint lab-check lab-doctor lab-budget lab-list

LAB := uv run --project lab --all-extras

lab-sync: ## install the lab environment (all extras)
	uv sync --project lab --all-extras

lab-test: ## lab tests, offline (pg and live markers are deselected)
	$(LAB) pytest -q -p no:cacheprovider lab/tests

lab-lint: ## ruff + mypy strict on lab/
	cd lab && uv run --all-extras ruff check . && uv run --all-extras ruff format --check . \
		&& uv run --all-extras mypy

lab-check: ## CI gate: lint, types, tests
	$(MAKE) lab-lint
	$(MAKE) lab-test

lab-doctor: ## what works and what is missing (no tokens)
	$(LAB) lab doctor

lab-budget: ## spend so far against the US$ caps
	$(LAB) lab budget

lab-list: ## registered lessons and cached runs
	$(LAB) lab list
