# Entry points for local development and deployment.
# Auth is local gcloud login (ADC); see README "認証".

AGENT     ?= sample_agent
AGENT_DIR := agents/$(AGENT)
# Every Python project in the repo; setup, lint, fmt and test cover all of them.
PROJECT_DIRS := agents/sample_agent shared/expense
TF_DIR    := infra/terraform
IMAGE     ?= $(AGENT):local
ADC       ?= $(HOME)/.config/gcloud/application_default_credentials.json

.DEFAULT_GOAL := help
.PHONY: help auth setup lint fmt test check web docker-build docker-run \
        tmp-check tmp-create tmp-destroy tf-init tf-plan tf-apply deploy deploy-dry-run deploy-image query list delete clean

help: ## Show targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  %-16s %s\n",$$1,$$2}'

auth: ## Local auth with gcloud (user login + ADC)
	gcloud auth login
	gcloud auth application-default login

setup: ## Install Python deps (uv), all projects
	for d in $(PROJECT_DIRS); do (cd $$d && uv sync) || exit 1; done

lint: ## Lint (ruff), all projects
	for d in $(PROJECT_DIRS); do (cd $$d && uv run ruff check . && uv run ruff format --check .) || exit 1; done

fmt: ## Format (ruff), all projects
	for d in $(PROJECT_DIRS); do (cd $$d && uv run ruff check --fix . && uv run ruff format .) || exit 1; done

test: ## Unit tests (no GCP access), all projects
	for d in $(PROJECT_DIRS); do (cd $$d && uv run pytest -q) || exit 1; done

check: lint test ## Lint + test + terraform validate
	cd $(TF_DIR) && terraform fmt -check && terraform init -backend=false -input=false >/dev/null && terraform validate

web: ## Run ADK dev UI locally (calls Gemini with your ADC)
	cd $(AGENT_DIR) && uv run adk web .

docker-build: ## Build the container image locally
	docker build -t $(IMAGE) $(AGENT_DIR)

docker-run: docker-build ## Run the container locally on :8080 with your ADC
	docker run --rm -p 8080:8080 --user $$(id -u):$$(id -g) \
	  --env-file $(AGENT_DIR)/.env \
	  -e GOOGLE_APPLICATION_CREDENTIALS=/tmp/adc.json \
	  -v $(ADC):/tmp/adc.json:ro \
	  $(IMAGE)

tf-init: ## terraform init
	cd $(TF_DIR) && terraform init

tf-plan: ## terraform plan
	cd $(TF_DIR) && terraform plan

tf-apply: ## terraform apply
	cd $(TF_DIR) && terraform apply

deploy-dry-run: ## Print the Agent Runtime config without deploying
	cd $(AGENT_DIR) && uv run python -m deploy.cli deploy --dry-run

deploy: ## Create/update Agent Runtime (built from the local Dockerfile)
	cd $(AGENT_DIR) && uv run python -m deploy.cli deploy

deploy-image: ## Create/update Agent Runtime from IMAGE_URI (pre-built image)
	cd $(AGENT_DIR) && uv run python -m deploy.cli deploy --mode image

query: ## Query the deployed agent: make query MSG="今何時？"
	cd $(AGENT_DIR) && uv run python -m deploy.cli query "$(MSG)"

list: ## List Agent Runtime resources
	cd $(AGENT_DIR) && uv run python -m deploy.cli list

delete: ## Delete the deployed Agent Runtime
	cd $(AGENT_DIR) && uv run python -m deploy.cli delete

tmp-check: ## Fail if labelled temporary cloud resources remain
	cd shared/expense && uv run python -m experiments.tmp_resources check

tmp-create: ## Create temporary resources (stops if any remain); infra/temporary
	cd shared/expense && uv run python -m experiments.tmp_resources create

tmp-destroy: ## Destroy temporary resources; then run tmp-check
	cd shared/expense && uv run python -m experiments.tmp_resources destroy

clean: ## Remove caches
	find . -name __pycache__ -not -path '*/.venv/*' -prune -exec rm -rf {} +
	rm -rf $(AGENT_DIR)/.pytest_cache $(AGENT_DIR)/.ruff_cache
