# ContextPilot — Developer Makefile
# Usage: make <target>
#
# Free + Pro tiers: no Docker needed — all storage is embedded (LanceDB + diskcache)
# Team tier only: docker compose up -d (postgres + redis + agent)

.PHONY: dev backend stop test test-backend test-ext lint format \
        package install-ext audit setup team-up team-down migrate help

BACKEND_DIR  := backend
EXT_DIR      := packages/vscode-extension
MCP_DIR      := packages/mcp-server
BROWSER_DIR  := packages/browser-extension
PORT         := 7723

# ── Free + Pro tier dev (no Docker required) ──────────────────────────────────

## dev: Start the FastAPI backend (Free/Pro tier — no Docker needed)
dev:
	@echo "→ Starting backend (LanceDB + diskcache — zero external deps)..."
	$(MAKE) backend

## backend: Start the FastAPI backend (foreground, hot-reload)
backend:
	cd $(BACKEND_DIR) && uv run uvicorn src.main:app --port $(PORT) --reload

# ── Team tier (Docker Compose — shared Postgres + Redis) ─────────────────────

## team-up: Start Team tier services (Postgres + Redis + agent) via Docker
team-up:
	@echo "→ Starting Team tier services..."
	docker compose up -d
	@echo "✓ Team tier running. Set STORAGE_BACKEND=postgres in backend/.env"

## team-down: Stop Team tier Docker services
team-down:
	docker compose down

## stop: Alias for team-down
stop: team-down

## migrate: Apply SQL migrations to Team tier Postgres
migrate:
	@for f in scripts/migrations/*.sql; do \
		echo "→ Applying $$f"; \
		psql -h 127.0.0.1 -U postgres -d contextpilot -f $$f; \
	done

## migrate-alembic: Run Alembic migrations (Team tier ORM changes)
migrate-alembic:
	cd $(BACKEND_DIR) && uv run alembic upgrade head

## migrate-new: Create a new Alembic migration (NAME= required)
migrate-new:
	@test -n "$(NAME)" || (echo "Usage: make migrate-new NAME=your_migration_name" && exit 1)
	cd $(BACKEND_DIR) && uv run alembic revision --autogenerate -m "$(NAME)"

# ── Testing ───────────────────────────────────────────────────────────────────

## test: Run all tests (backend + extension)
test: test-backend test-ext

## test-backend: Run backend pytest suite
test-backend:
	cd $(BACKEND_DIR) && uv run pytest tests/ -v

## test-ext: Run VS Code extension vitest suite
test-ext:
	cd $(EXT_DIR) && npm test

# ── Code quality ──────────────────────────────────────────────────────────────

## lint: Run ruff (backend) and tsc --noEmit (extension + MCP)
lint:
	cd $(BACKEND_DIR) && uv run ruff check src tests
	cd $(EXT_DIR) && npx tsc --noEmit
	cd $(MCP_DIR) && npx tsc --noEmit

## format: Auto-format backend with ruff
format:
	cd $(BACKEND_DIR) && uv run ruff format src tests
	cd $(BACKEND_DIR) && uv run ruff check --fix src tests

# ── Performance ───────────────────────────────────────────────────────────────

## audit: Run the performance audit (backend must be running)
audit:
	cd $(BACKEND_DIR) && uv run python ../scripts/perf_audit.py

# ── Packaging ────────────────────────────────────────────────────────────────

## package: Build the VS Code extension VSIX
package:
	cd $(EXT_DIR) && npm run compile && npx vsce package

## install-ext: Install the latest VSIX into VS Code
install-ext:
	code --install-extension $(shell ls $(EXT_DIR)/*.vsix | tail -1)

# ── First-time setup ─────────────────────────────────────────────────────────

## setup: Install all dependencies (run once after cloning)
setup:
	@echo "→ Installing backend deps (lancedb + diskcache — no Postgres/Redis needed)..."
	cd $(BACKEND_DIR) && uv sync
	@echo "→ Installing extension deps..."
	cd $(EXT_DIR) && npm install
	@echo "→ Installing MCP server deps..."
	cd $(MCP_DIR) && npm install
	@echo "→ Installing browser extension deps..."
	cd $(BROWSER_DIR) && npm install 2>/dev/null || true
	@echo "→ Copying .env.example → backend/.env (if not exists)..."
	@test -f $(BACKEND_DIR)/.env || cp $(BACKEND_DIR)/.env.example $(BACKEND_DIR)/.env
	@echo ""
	@echo "✓ Setup complete. Add your GEMINI_API_KEY to backend/.env, then:"
	@echo "  make dev   (starts the backend)"
	@echo "  Press F5 in VS Code to launch the extension"

## help: Show available targets
help:
	@grep -E '^## ' Makefile | sed 's/^## //' | column -t -s ':'
