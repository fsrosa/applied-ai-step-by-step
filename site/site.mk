# Site targets. Included by the root Makefile (`-include site/site.mk`).
.PHONY: site-install site-dev site-build site-build-preview site-test site-e2e site-check

SITE_NPM := npm --prefix site

site/node_modules: site/package.json site/package-lock.json
	$(SITE_NPM) ci
	@touch $@

site-install: site/node_modules ## install site dependencies (npm ci)

site-dev: site/node_modules ## run the site in dev mode (preview content) on :4321
	$(SITE_NPM) run dev

site-build: site/node_modules ## production build into site/dist
	$(SITE_NPM) run build

site-build-preview: site/node_modules ## preview build (fixtures, noindex) into site/dist-preview
	$(SITE_NPM) run build:preview

site-test: site/node_modules ## site unit and component tests
	$(SITE_NPM) test

site-e2e: site/node_modules ## Playwright e2e + axe against both builds
	$(SITE_NPM) run test:e2e

site-check: ## CI gate: npm ci, lint, typecheck, tests, both builds, bundle budget
	$(SITE_NPM) ci
	$(SITE_NPM) run lint
	$(SITE_NPM) run typecheck
	$(SITE_NPM) test
	$(SITE_NPM) run build
	$(SITE_NPM) run build:preview
	$(SITE_NPM) run budget
