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

# Run all tests
test: test-backend test-frontend

[working-directory: 'backend']
test-backend *ARGS:
    uv run pytest {{ARGS}}

[working-directory: 'frontend']
test-frontend:
    pnpm test

# Lint and type-check everything (run before every commit)
lint: lint-backend lint-frontend

[working-directory: 'backend']
lint-backend:
    uv run ruff check .
    uv run ruff format --check .
    uv run pyright

[working-directory: 'frontend']
lint-frontend:
    pnpm lint
    pnpm typecheck

# Auto-format and auto-fix lint issues
[working-directory: 'backend']
fmt:
    uv run ruff format .
    uv run ruff check --fix .

# Real-model agent evals, e.g. `just evals --model gemini-3.5-flash-lite`
[working-directory: 'backend']
evals *ARGS:
    uv run python ../evals/run_evals.py {{ARGS}}
