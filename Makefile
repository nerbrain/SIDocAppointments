.PHONY: up down logs migrate seed test cov shell psql build

up:        ## Start the stack
	docker compose up -d

down:      ## Stop the stack
	docker compose down

logs:      ## Follow API logs
	docker compose logs -f api

migrate:   ## Apply database migrations
	docker compose exec api alembic upgrade head

seed:      ## Seed doctors and patients
	docker compose exec api python -m app.db.seed

test:      ## Run the test suite
	docker compose exec api pytest -v

cov:       ## Run tests with coverage
	docker compose exec api pytest --cov=app --cov-report=term-missing

shell:     ## Shell inside the API container
	docker compose exec api bash

psql:      ## Open psql on the dev database
	docker compose exec db psql -U clinic -d clinic

build:     ## Build the production image
	docker build -t sidoc-api .