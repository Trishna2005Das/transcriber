# Demo-branch Makefile.
# Two halves now:
#   - public/ : static frontend served by Vercel
#   - server/ : Node WebSocket server deployed to Render
#
# The `build` target only produces the Vercel-side artefact; Render
# builds the server itself from server/Dockerfile.

.PHONY: build dev clean install dev-server install-server

# ---------- Frontend (Vercel) ----------

install: ## install root-level dev deps (only needed if you add lint tooling later)
	npm install

build: ## copy frontend/ -> public/ ; that is what Vercel ships
	mkdir -p public
	rm -rf public/*
	cp frontend/index.html frontend/app.js frontend/style.css frontend/tokens.css public/
	@if [ -d frontend/assets ]; then cp -r frontend/assets public/; fi

dev: build ## serve public/ on a static dev server
	@echo "Open http://localhost:8000 in a browser. Ctrl-C to stop."
	@python3 -m http.server 8000 -d public

clean: ## remove the generated public/ directory
	rm -rf public

# ---------- Backend (Render) ----------

install-server: ## install server-side deps locally for development
	cd server && npm install

dev-server: ## run the WS server locally with --watch on :8080
	cd server && npm run dev

help:
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-15s\033[0m %s\n", $$1, $$2}'
