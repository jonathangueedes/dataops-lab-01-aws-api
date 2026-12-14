SHELL := /bin/bash
.DEFAULT_GOAL := help
.RECIPEPREFIX := >

.PHONY: help venv build up test down up-minikube down-minikube lint clean

help: ## Show this help
> @grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

venv: .venv/.installed

.venv/.installed: requirements.txt
> python3 -m venv .venv
> .venv/bin/pip install --quiet --upgrade pip
> .venv/bin/pip install --quiet -r requirements.txt
> @touch .venv/.installed

build: ## Build the pinned AWS Emulator image
> bash scripts/build-image.sh

up: venv build ## Start with Docker Compose, wait, and bootstrap resources
> bash scripts/up-compose.sh

test: venv ## Run smoke tests against the running emulator
> bash scripts/smoke-test.sh

down: ## Stop Compose and remove runtime state
> bash scripts/down.sh

up-minikube: venv build ## Deploy to minikube, port-forward, and bootstrap
> bash scripts/up-minikube.sh

down-minikube: ## Remove minikube resources and port-forward
> bash scripts/down-minikube.sh

lint: ## Validate shell and Python syntax
> bash scripts/lint.sh

clean: ## Remove local venv and runtime data
> rm -rf .venv .runtime
