# Common commands for the backend (FastAPI) and frontend (Next.js).
# Run `make` or `make help` to list them. No need to activate the venv first.

PYTHON_EXECUTABLE := backend/.venv/bin/python

.DEFAULT_GOAL := help
.PHONY: help setup backend frontend dev db-check db-migrate db-revision test lint check build start docker-up docker-down

help: ## Show this list
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-16s %s\n", $$1, $$2}'

setup: ## Install backend and frontend dependencies
	test -d backend/.venv || python3 -m venv backend/.venv
	$(PYTHON_EXECUTABLE) -m pip install -r backend/requirements.txt
	$(PYTHON_EXECUTABLE) -m pip install -e backend
	cp -n backend/.env.example backend/.env || true
	cd frontend && npm ci
	cp -n frontend/.env.example frontend/.env.local || true

backend: ## Start FastAPI on :8000 with reload
	cd backend && .venv/bin/python -m uvicorn app.main:app --reload

frontend: ## Start Next.js dev server on :3000
	cd frontend && npm run dev

dev: ## Start backend and frontend together (Ctrl+C stops both)
	@trap 'kill 0' INT TERM EXIT; \
	$(MAKE) backend & \
	$(MAKE) frontend & \
	wait

db-check: ## Connect to PostgreSQL and show the database name and user
	cd backend && .venv/bin/python -m app.database

db-migrate: ## Apply Alembic migrations up to the latest revision
	cd backend && .venv/bin/alembic upgrade head

db-revision: ## Autogenerate an Alembic revision (usage: make db-revision MESSAGE="add a column")
	cd backend && .venv/bin/alembic revision --autogenerate -m "$(MESSAGE)"

test: ## Run offline backend tests
	cd backend && .venv/bin/python -m pytest

lint: ## Ruff (backend) and ESLint (frontend)
	cd backend && .venv/bin/ruff check .
	cd frontend && npm run lint

check: lint test ## Lint, type-check and test everything
	cd frontend && npm run typecheck

build: ## Production build of the frontend
	cd frontend && npm run build

start: ## Serve the built frontend
	cd frontend && npm run start

docker-up: ## Build and start everything in Docker, in the background
	docker compose up -d --build

docker-down: ## Stop the Docker containers; the database is kept
	docker compose down
