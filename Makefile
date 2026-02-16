.PHONY: help up down build logs test lint migrate shell

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-15s\033[0m %s\n", $$1, $$2}'

up: ## Start all services
	docker compose up --build -d

down: ## Stop all services
	docker compose down

build: ## Rebuild containers
	docker compose build

logs: ## Tail logs from all services
	docker compose logs -f

test: ## Run tests
	docker compose exec app pytest tests/ -v --cov=src

lint: ## Run linter + formatter check
	docker compose exec app ruff check src/ tests/
	docker compose exec app ruff format --check src/ tests/

migrate: ## Run database migrations
	docker compose exec app alembic upgrade head

shell: ## Open a Python shell in the app container
	docker compose exec app python
