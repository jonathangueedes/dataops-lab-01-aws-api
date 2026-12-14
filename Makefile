SHELL := /bin/bash
.DEFAULT_GOAL := help
.RECIPEPREFIX := >

.PHONY: help up down test lint

help: ## Show this help
> @grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-10s\033[0m %s\n", $$1, $$2}'

up: ## Start the lab (not implemented)
> @echo "Shell only: implementation pending. See README.md."

down: ## Stop the lab (not implemented)
> @echo "Nothing to stop yet."

test: ## Run smoke tests (not implemented)
> @echo "No tests yet."

lint: ## Run lightweight checks (not implemented)
> @echo "No lint configured yet."
