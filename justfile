# Task runner. `just` lists the recipes.
# Recipes are one-liners so they run the same in PowerShell (Windows) and sh (Linux/CI).

set windows-shell := ["powershell.exe", "-NoLogo", "-NoProfile", "-Command"]

compose := "docker compose -f docker-compose.dev.yml"

default:
    @just --list

# One-time setup after cloning: install dependencies and the git pre-commit hook
setup:
    cd backend; uv sync --locked
    cd frontend; pnpm install --frozen-lockfile
    pre-commit install

# Start the dev stack (db, migrate, api, web); Ctrl-C to stop
dev:
    {{compose}} up --build

# Stop the dev stack (data volumes are kept)
down:
    {{compose}} down

# Apply database migrations (alembic upgrade head) in the dev stack
migrate:
    {{compose}} run --rm migrate

# Start only Postgres (for backend tests and scripts run on the host) and wait until healthy
db-up:
    {{compose}} up -d --wait db

# Print an APP_PASSWORD_HASH line for .env (asks for the password twice)
[working-directory: 'backend']
hash-password:
    uv run python -m app.auth hash

# Print a random SESSION_SECRET line for .env
[working-directory: 'backend']
gen-secret:
    uv run python -m app.auth secret

# Print a random MCP_TOKEN line for .env (bearer token for /mcp)
[working-directory: 'backend']
gen-mcp-token:
    uv run python -m app.auth mcp-token

# Print a new VAPID key pair for Web Push (.env lines). Once only: new keys drop every phone
[working-directory: 'backend']
gen-vapid:
    uv run python ../scripts/gen_vapid.py

# Print a TOKEN_ENCRYPTION_KEY line for .env (encrypts the stored Google token)
[working-directory: 'backend']
gen-token-key:
    uv run python ../scripts/gen_token_key.py

# Copy the tutorial's SQLite pm.db into Postgres, e.g. `just import-tutorial C:\old\pm.db`
[working-directory: 'backend']
import-tutorial PATH: migrate
    uv run python ../scripts/import_tutorial_db.py "{{join(invocation_directory_native(), PATH)}}"

# Run all tests
test: test-backend test-frontend

# Backend tests need Postgres; the test database (aipm_test) is recreated on each run
[working-directory: 'backend']
test-backend *ARGS: db-up
    uv run pytest {{ARGS}}

[working-directory: 'frontend']
test-frontend:
    pnpm test

# Playwright e2e on a phone viewport: throwaway API on :8001 (db aipm_e2e) + production build
[working-directory: 'frontend']
e2e *ARGS: db-up
    pnpm exec playwright install chromium
    pnpm e2e {{ARGS}}

# Regenerate frontend/openapi.json and the TypeScript API types after changing API models
[working-directory: 'backend']
openapi:
    uv run python ../scripts/export_openapi.py
    cd ../frontend; pnpm gen:api

# Serve the production build to your phone over HTTPS via Tailscale Serve (needs `just dev` running)
[working-directory: 'frontend']
phone:
    pnpm build
    tailscale serve --bg 4173
    pnpm preview --host 127.0.0.1 --port 4173 --strictPort

# Stop serving to the tailnet (undoes `just phone`)
phone-stop:
    tailscale serve reset

# Lint and type-check everything (run before every commit)
lint: lint-backend lint-frontend

[working-directory: 'backend']
lint-backend:
    uv run ruff check . ../scripts ../evals
    uv run ruff format --check . ../scripts ../evals
    uv run pyright

[working-directory: 'frontend']
lint-frontend:
    pnpm lint
    pnpm typecheck

# Auto-format and auto-fix lint issues
[working-directory: 'backend']
fmt:
    uv run ruff format . ../scripts ../evals
    uv run ruff check --fix . ../scripts ../evals

# Real-model agent evals (cost quota): `just evals --model <id>` (repeat --model to compare), `--fake` for a free plumbing check
[working-directory: 'backend']
evals *ARGS:
    uv run python ../evals/run_evals.py {{ARGS}}
