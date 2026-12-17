# IB Status - common tasks. Run `make help` for the list.
SHELL := /usr/bin/env bash
.DEFAULT_GOAL := help

CLUSTER   ?= ib-status
TAG       ?= local
REGISTRY  ?= ghcr.io/israelb014
SERVICES  := api worker web
PY        ?= python3
TEST_DATABASE_URL ?= postgresql+psycopg://test:test@localhost:5432/ibstatus_test

.PHONY: help up down logs test lint images kind-up kind-load kind-down tf-apply tf-destroy smoke

help: ## Show this help
	@grep -E '^[a-z-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

up: ## Build and start the full local stack (docker compose)
	docker compose up -d --build
	@echo "Dashboard:  http://localhost:8080"
	@echo "API:        http://localhost:8000/api/status"
	@echo "Prometheus: http://localhost:9090"
	@echo "Grafana:    http://localhost:3000"

down: ## Stop the local stack and delete its volumes
	docker compose down -v

logs: ## Follow logs of the local stack
	docker compose logs -f

test: ## Run unit tests (needs Postgres at TEST_DATABASE_URL)
	cd app && TEST_DATABASE_URL="$(TEST_DATABASE_URL)" $(PY) -m pytest

lint: ## Ruff, mypy, hadolint, helm lint, terraform fmt/validate, tflint
	cd app && $(PY) -m ruff check . && $(PY) -m ruff format --check . && $(PY) -m mypy
	hadolint services/*/Dockerfile
	helm dependency build deploy/helm/ib-status >/dev/null
	helm lint --strict deploy/helm/ib-status -f deploy/helm/ib-status/values-ci.yaml
	terraform -chdir=infra/terraform fmt -check -recursive
	terraform -chdir=infra/terraform init -backend=false -input=false >/dev/null
	terraform -chdir=infra/terraform validate
	cd infra/terraform && tflint --init >/dev/null && tflint

images: ## Build the three images locally with tag $(TAG)
	@for s in $(SERVICES); do \
	  docker build -f services/$$s/Dockerfile -t $(REGISTRY)/ib-status-$$s:$(TAG) . || exit 1; \
	done

kind-up: images ## Create the kind cluster and side-load the images
	kind get clusters | grep -qx $(CLUSTER) || kind create cluster --config deploy/kind/kind-config.yaml
	@for s in $(SERVICES); do kind load docker-image --name $(CLUSTER) $(REGISTRY)/ib-status-$$s:$(TAG); done

kind-down: ## Delete the kind cluster
	kind delete cluster --name $(CLUSTER)

tf-apply: ## Terraform: ingress-nginx, kube-prometheus-stack and ib-status into kind
	helm dependency build deploy/helm/ib-status
	terraform -chdir=infra/terraform init -input=false
	terraform -chdir=infra/terraform apply -auto-approve -var image_tag=$(TAG) -var image_registry=$(REGISTRY)

tf-destroy: ## Terraform destroy
	terraform -chdir=infra/terraform destroy -auto-approve -var image_tag=$(TAG) -var image_registry=$(REGISTRY)

smoke: ## Smoke tests through the kind ingress
	scripts/smoke-test.sh http://localhost ib-status.localtest.me
