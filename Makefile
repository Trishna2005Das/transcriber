# Demo-branch Makefile. Three targets, that's all the runbook needs.

.PHONY: build dev clean install

install: ## install Node deps (one-shot)
	npm install

build: ## copy frontend/ → public/ (Vercel reads public/)
	mkdir -p public
	cp -r frontend/. public/

dev: ## local dev server via Vercel CLI (requires `npm i -g vercel`)
	vercel dev

clean: ## remove the generated public/ directory
	rm -rf public

help:
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'
