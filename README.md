# IB Status

[![ci](https://github.com/israelb014/ib-status/actions/workflows/ci.yml/badge.svg)](https://github.com/israelb014/ib-status/actions/workflows/ci.yml)
[![build](https://github.com/israelb014/ib-status/actions/workflows/build.yml/badge.svg)](https://github.com/israelb014/ib-status/actions/workflows/build.yml)
[![e2e](https://github.com/israelb014/ib-status/actions/workflows/e2e.yml/badge.svg)](https://github.com/israelb014/ib-status/actions/workflows/e2e.yml)
[![release](https://github.com/israelb014/ib-status/actions/workflows/release.yml/badge.svg)](https://github.com/israelb014/ib-status/actions/workflows/release.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**IB Status is a small uptime monitor that I deploy the way production services are deployed.**
A Python worker checks my sites every 60 seconds (HTTP status, latency, TLS certificate expiry) and
stores the results in PostgreSQL. A FastAPI service serves them as JSON and Prometheus metrics, and an
nginx dashboard shows them. The point of the project is the platform around it: hardened multi-stage containers, a Helm chart with
NetworkPolicies, HPA and PDB, Terraform that builds the whole stack (ingress, monitoring, app), and a
GitHub Actions pipeline that lints, tests, scans, builds and pushes the images, then deploys them to a
real Kubernetes cluster (kind) and smoke-tests the result on every merge. It all runs for free, with
no cloud account and no secrets beyond `GITHUB_TOKEN`.

![IB Status dashboard](docs/dashboard.png)

<sub>Real data from the worker and API checking the live sites, captured with [`scripts/screenshot.cjs`](scripts/screenshot.cjs) (Playwright). The red card is a real outage: that host resets TLS connections on port 443.</sub>

## What this demonstrates

| Area | Where to look |
|---|---|
| **Containers** | Multi-stage Dockerfiles on pinned slim bases. They run as a non-root user with a read-only root filesystem, a `HEALTHCHECK` and no shell tools. See [`services/`](services). |
| **Kubernetes** | Deployments, Services, Ingress, HPA, PDB, a Job and a ServiceMonitor. Pods have default-deny NetworkPolicies, the `restricted` securityContext, probes and resource limits. See [`deploy/helm/ib-status/templates`](deploy/helm/ib-status/templates). |
| **Helm** | The chart has a Bitnami PostgreSQL dependency and an Alembic migration hook (`pre-upgrade`). Values come in two sets: production defaults and kind CI. See [`deploy/helm/ib-status`](deploy/helm/ib-status). |
| **Terraform / IaC** | The `kubernetes`, `helm` and `random` providers create the namespaces, ingress-nginx, kube-prometheus-stack and the app. The DB password comes from `random_password`. See [`infra/terraform`](infra/terraform). |
| **CI/CD** | Four GitHub Actions workflows with pinned action SHAs, concurrency groups, and pip, Terraform and Docker layer caching. See [`.github/workflows`](.github/workflows). |
| **Observability** | `/metrics` exposes a latency histogram, an up gauge and a checks counter. Prometheus Operator scrapes it through a ServiceMonitor, and a Grafana dashboard ships as code. |
| **Security scanning** | Trivy fails the build on CRITICAL vulnerabilities. Checkov scans the Helm chart and Terraform, hadolint checks the Dockerfiles, syft produces SPDX SBOMs, and Dependabot is enabled. |
| **Testing** | pytest runs against a real PostgreSQL service container with a coverage gate of 80% or more (currently about 99%). ruff and strict mypy also run in CI. |

## Architecture

```mermaid
flowchart LR
    user([Browser]) -->|HTTP| ing[ingress-nginx]
    subgraph k8s["Kubernetes (kind in CI)"]
      subgraph ns["namespace: ib-status (default-deny NetworkPolicies)"]
        ing -->|"/"| web["web<br/>nginx static dashboard"]
        ing -->|"/api, /healthz, /readyz"| api["api x2..5<br/>FastAPI + HPA + PDB"]
        api --> pg[("PostgreSQL 16<br/>Bitnami chart")]
        worker["worker<br/>checks every 60s"] --> pg
        job["migration Job<br/>Alembic (Helm hook)"] --> pg
        cm[/"ConfigMap<br/>targets.yaml"/] -.-> worker
        sec[/"Secret<br/>DB password (Terraform random_password)"/] -.-> api & worker & job & pg
      end
      subgraph mon["namespace: monitoring"]
        prom["Prometheus<br/>(kube-prometheus-stack)"] -->|"ServiceMonitor /metrics"| api
        graf[Grafana] --> prom
      end
    end
    worker -->|"HTTPS GET + TLS expiry"| sites(["Monitored sites"])
```

The CI/CD flow:

```mermaid
flowchart LR
    push[git push] --> ci["ci.yml<br/>ruff, mypy, pytest+Postgres,<br/>hadolint, helm lint,<br/>terraform validate, tflint, checkov"]
    push --> build["build.yml<br/>buildx, Trivy (CRITICAL = fail),<br/>syft SBOM, push to GHCR"]
    build -->|workflow_run| e2e["e2e.yml<br/>kind, terraform apply,<br/>smoke tests via ingress,<br/>Prometheus scrape check, destroy"]
    tag[tag v*] --> release["release.yml<br/>GitHub Release + changelog"]
    tag --> build
```

## Run it locally (one command)

Requirements: Docker with Compose v2.

```bash
make up
```

| URL | What |
|---|---|
| http://localhost:8080 | Dashboard |
| http://localhost:8000/api/status | API (also `/api/targets`, `/api/history/<id>?hours=24`, `/metrics`) |
| http://localhost:9090 | Prometheus |
| http://localhost:3000 | Grafana, with the **IB Status** dashboard already provisioned |

`make down` stops everything and deletes the volumes. Compose runs the same images as Kubernetes. A
one-shot `migrate` service runs `alembic upgrade head` before `api` and `worker` start.

### Full Kubernetes stack on your machine

Requirements: Docker, kind, kubectl, helm and terraform.

```bash
make kind-up    # kind cluster with ports 80/443 + images side-loaded
make tf-apply   # ingress-nginx, kube-prometheus-stack, ib-status (Terraform)
make smoke      # the same smoke tests CI runs
make kind-down
```

### Tests and linters

```bash
make test   # needs a Postgres at TEST_DATABASE_URL (CI uses a service container)
make lint   # ruff, mypy, hadolint, helm lint, terraform fmt/validate, tflint
```

## How CI deploys to Kubernetes

1. **`ci.yml`** runs on every push and PR. It runs ruff, mypy (strict) and pytest with coverage against
   a `postgres:16` service container, then hadolint, `helm lint --strict`, `terraform fmt -check` and
   `validate`, tflint and Checkov on the Helm chart and Terraform.
2. **`build.yml`** runs on `main` and `v*` tags. For each of `api`, `worker` and `web` it builds with
   buildx (GitHub Actions layer cache), runs a **Trivy scan that fails on CRITICAL**, generates an
   **SPDX SBOM with syft** (uploaded as an artifact) and pushes to
   `ghcr.io/israelb014/ib-status-<service>`. Images are tagged with the git SHA, and tag builds also
   get the version.
3. **`e2e.yml`** runs after every successful build on `main`, once a week and on demand. It:
   - creates a kind cluster (`helm/kind-action`) with host ports 80/443;
   - pulls the scanned SHA images with the job's own `GITHUB_TOKEN` and **side-loads them into kind**
     (`kind load`). The cluster never pulls from GHCR, so the e2e test doesn't depend on package
     visibility. GitHub has no API for changing package visibility with `GITHUB_TOKEN`.
   - `terraform apply` creates the namespaces, ingress-nginx, kube-prometheus-stack, the DB Secret from
     `random_password`, and the ib-status chart from the local path with `image_tag = <sha>`;
   - waits for the rollouts, then runs [`scripts/smoke-test.sh`](scripts/smoke-test.sh) **through the
     ingress**. It checks `/healthz` and `/readyz`, that `/api/status` lists every target in
     `config/targets.yaml` with at least one result within 3 minutes, `/api/history`, and that
     `/metrics` exposes the expected metric names;
   - runs [`scripts/verify-prometheus.sh`](scripts/verify-prometheus.sh), which checks that Prometheus
     discovered the ServiceMonitor, that every api target is `up` and that `ibstatus_target_up` can be
     queried;
   - prints `kubectl get all` to the job summary, then runs `terraform destroy` and deletes the cluster.
4. **`release.yml`** runs on `v*` tags. It creates a GitHub Release whose changelog is generated from
   the commits since the previous tag.

## Design notes

- **Migrations as a Helm hook.** The Alembic Job runs as `pre-upgrade`, so the schema is migrated
  before new pods roll out. On the *first* install it runs as `post-install`. The bundled PostgreSQL is
  part of the same release, so it doesn't exist yet during `pre-install`. Until the schema exists,
  `/readyz` only checks DB connectivity and the worker retries.
- **Metrics are derived from the database.** The worker writes to Postgres, and the API's Prometheus
  collector aggregates `check_results`. Every API replica returns identical numbers, and restarts don't
  reset counters.
- **The secret is a file, not an env var.** Pods read the DB password from a mounted Secret
  (`DB_PASSWORD_FILE`), which keeps it out of `env` dumps and crash reports.
- **NetworkPolicies are default-deny.** Only these paths are open:
  - ingress controller to web and api;
  - Prometheus (`monitoring` namespace) to api;
  - api, worker and migration Job to Postgres;
  - all pods to DNS;
  - worker to the public internet on 80/443, excluding private ranges (an SSRF guard).
- **PostgreSQL 16.** Bitnami moved versioned images to `bitnamilegacy/*` in 2025, so the chart pins
  `bitnamilegacy/postgresql:16.6.0`. A production setup would use a managed database or the Bitnami
  Secure Images subscription.
- **ingress-nginx.** The upstream project went into retirement in 2026. The ingress is a standard
  `networking.k8s.io/v1` Ingress, so moving to another controller (or to Gateway API) only touches the
  Terraform release and `ingress.className`.

## Terraform state

The demo uses local state because the kind cluster is ephemeral. In production, state belongs in a
remote backend with locking and encryption. The block is already in
[`infra/terraform/versions.tf`](infra/terraform/versions.tf), commented out:

```hcl
# backend "s3" {
#   bucket       = "ib-status-terraform-state"
#   key          = "ib-status/terraform.tfstate"
#   region       = "eu-central-1"
#   encrypt      = true
#   use_lockfile = true
# }
```

Nothing secret is committed. The DB password exists only in Terraform state and in the cluster Secret.

## Repository layout

```
app/                    Python package (api, worker, checker), Alembic migrations, tests
services/{api,worker,web}/Dockerfile
web/                    static dashboard + nginx config
config/targets.yaml     monitored targets
deploy/compose/         Prometheus + Grafana provisioning for docker compose
deploy/helm/ib-status/  Helm chart (+ Grafana dashboard JSON)
deploy/kind/            kind cluster config
infra/terraform/        Terraform: namespaces, ingress-nginx, kube-prometheus-stack, app
scripts/                smoke tests, Prometheus verification
docs/RUNBOOK.md         operations runbook
```

## Monitored targets

Targets live in [`config/targets.yaml`](config/targets.yaml) for Compose and in `targets` in the Helm
values for Kubernetes. The Hebrew domain `תוקן.ישראל` is stored as punycode
(`xn--9dbuxk.xn--4dbrk0ce`), computed with Python's `idna` codec. A unit test checks it.

See [docs/RUNBOOK.md](docs/RUNBOOK.md) to add a target, roll back a release or rotate the DB password.

## Related projects

The same uptime-monitoring domain, taken through other parts of the DevOps toolbox:

| Repo | What it adds |
|---|---|
| [ib-gitops](https://github.com/israelb014/ib-gitops) | Argo CD app-of-apps deploying this chart to dev and prod with Kustomize, PR-based promotion, Sealed Secrets, Loki + Grafana, Prometheus alerts to ntfy and Kyverno policies, tested end to end on kind |
| [ib-ansible](https://github.com/israelb014/ib-ansible) | Ansible collection that hardens, monitors and backs up the Linux servers underneath, Molecule-tested on Ubuntu 24.04, Debian 12 and Rocky 9 |
| [ib-aws](https://github.com/israelb014/ib-aws) | Serverless version on AWS (EventBridge, Lambda, DynamoDB, HTTP API) in Terraform modules, tested against an emulator in CI |

## License

[MIT](LICENSE)
