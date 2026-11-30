# Infra targets, included by the root Makefile. Runbook: infra/README.md

.PHONY: infra-preflight infra-up infra-down infra-reset infra-status infra-health infra-logs \
	infra-smoke infra-test infra-config infra-pull ocr-up ocr-down

ifneq ($(filter arm64 aarch64,$(shell uname -m)),)
TEI_TAG ?= cpu-arm64-1.10.0
else
TEI_TAG ?= cpu-1.10.0
endif
export TEI_TAG

INFRA_COMPOSE := docker compose --project-directory infra --env-file .env -f infra/compose.yaml
INFRA_PY := uv run --no-project --python 3.12 python infra/smoke.py
# Read one value from .env without sourcing it (values may contain spaces).
infra_env = $(shell sed -n 's/^$(1)=//p' .env 2>/dev/null | tail -n 1)

infra-preflight: ## validate .env and free host ports before starting infra
	@$(INFRA_PY) --preflight

infra-up: infra-preflight ## start every infra service and wait until healthy
	$(INFRA_COMPOSE) up -d --wait --wait-timeout 600
	@echo ""
	@echo "  Langfuse UI   $(call infra_env,LANGFUSE_HOST)  (login: $(call infra_env,LANGFUSE_INIT_USER_EMAIL), password in .env)"
	@echo "  LiteLLM       $(call infra_env,LITELLM_BASE_URL)  (Bearer LITELLM_MASTER_KEY)"
	@echo "  Lab Postgres  $(call infra_env,PGVECTOR_URL)"
	@echo "  TEI rerank    $(call infra_env,TEI_RERANK_URL)"
	@echo ""
	@echo "  Next: make infra-smoke"

infra-down: ## stop infra, Docling included (data in infra/data is kept)
	$(INFRA_COMPOSE) --profile ocr down

# Docling (~2.2 GB image, layout + OCR models baked in) runs beside the stack on a 16 GB Docker VM.
# On a tighter host (e.g. an 8 GB VPS) stop Langfuse first: `$(INFRA_COMPOSE) stop langfuse-web
# langfuse-worker langfuse-clickhouse`, then `make infra-up` after `make ocr-down`.
ocr-up: ## start Docling (profile ocr) on DOCLING_URL and wait until healthy
	$(INFRA_COMPOSE) --profile ocr up -d --wait --wait-timeout 600 docling
	@echo "  Docling       $(call infra_env,DOCLING_URL)  (POST /v1/convert/file, docs at /docs)"

ocr-down: ## stop and remove Docling; the rest of the stack keeps running
	$(INFRA_COMPOSE) --profile ocr rm -sf docling

infra-reset: ## DELETE all infra data (CONFIRM=1 skips the prompt; RESET_MODELS=1 also drops the TEI model)
	@if [ "$(CONFIRM)" != "1" ]; then \
		printf "This deletes every trace, Langfuse user/key and lab DB row in infra/data. Type 'yes' to continue: "; \
		read answer; [ "$$answer" = "yes" ] || { echo "Aborted, nothing deleted."; exit 1; }; \
	fi
	$(INFRA_COMPOSE) --profile ocr down -v --remove-orphans
	@keep=$$([ "$(RESET_MODELS)" = "1" ] || echo "! -name tei-models"); \
	mkdir -p infra/data && docker run --rm -v "$(CURDIR)/infra/data:/data" alpine:3.24.4 \
		sh -c "find /data -mindepth 1 -maxdepth 1 $$keep -exec rm -rf {} +"
	@echo "infra/data cleared$$([ "$(RESET_MODELS)" = "1" ] || echo ' (kept tei-models/)'). Run: make infra-up"

infra-status: ## container health + health endpoints (no API or LLM calls)
	$(INFRA_COMPOSE) ps
	@$(INFRA_PY) --health-only

infra-health: infra-status ## alias of infra-status

infra-logs: ## follow logs (SERVICE=name for one service)
	$(INFRA_COMPOSE) logs -f --tail=200 $(SERVICE)

infra-smoke: ## end-to-end smoke test (provider checks SKIP without OPENCODE_API_KEY / OPENROUTER_API_KEY)
	@$(INFRA_PY)

infra-test: ## unit tests for the infra toolkit
	uv run --no-project --python 3.12 --with pytest pytest -q -p no:cacheprovider -o "pythonpath=infra infra/litellm/guardrails" infra/tests

infra-config: ## validate compose interpolation against .env (CI-safe, no daemon)
	$(INFRA_COMPOSE) config -q
	$(INFRA_COMPOSE) --profile ocr config -q

infra-pull: ## pull pinned images
	$(INFRA_COMPOSE) pull
	@echo "Docling (profile ocr) is pulled on first make ocr-up."
