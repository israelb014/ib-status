# IB Status runbook

All commands assume the `ib-status` namespace and the Helm release `ib-status`.

```bash
export NS=ib-status
```

## 1. Debug a failing pod

1. **Find it and read its state.**
   ```bash
   kubectl -n $NS get pods -o wide
   kubectl -n $NS describe pod <pod>          # Events at the bottom: probes, OOMKilled, image pulls
   kubectl -n $NS get events --sort-by=.lastTimestamp | tail -30
   ```
2. **Read the logs**, including the previous crashed container.
   ```bash
   kubectl -n $NS logs <pod> --tail=200
   kubectl -n $NS logs <pod> --previous --tail=200
   kubectl -n $NS logs -l app.kubernetes.io/component=worker --tail=100 --prefix
   ```
3. **Match the symptom.**

   | Symptom | Likely cause | Check / fix |
   |---|---|---|
   | `ImagePullBackOff` / `ErrImageNeverPull` | Wrong tag, or the image isn't loaded into kind | `kubectl -n $NS get deploy -o jsonpath='{..image}'`; `kind load docker-image ...` |
   | api not `Ready`, `/readyz` returns 503 | DB unreachable | `kubectl -n $NS get pods -l app.kubernetes.io/name=postgresql`; verify the Secret exists; check the `db-access` NetworkPolicy |
   | api 500 on `/api/status` | Migrations not applied | `kubectl -n $NS logs job/ib-status-migrate`; re-run with `helm upgrade` (the hook runs `pre-upgrade`) |
   | worker `CrashLoopBackOff` / liveness failing | Heartbeat file stale | Logs say why the loop is stuck; `kubectl -n $NS exec deploy/ib-status-worker -- python -m ibstatus.healthcheck worker; echo $?` |
   | worker logs `ConnectError` for every target | Egress blocked | `kubectl -n $NS get networkpolicy ib-status-worker -o yaml` (ports 80/443 to public IPs only) |
   | `OOMKilled` | Memory limit too low | Raise `api.resources.limits.memory` / `worker.resources...` in values |
   | 404 from ingress | Host header or ingress class | `kubectl -n $NS get ingress`; `curl -H "Host: <host>" http://<ingress>/healthz` |

4. **Get a shell-less look inside.** Images have no shell by design. Use an ephemeral debug container:
   ```bash
   kubectl -n $NS debug -it <pod> --image=busybox:1.37 --target=api -- sh
   ```
5. **Check connectivity from the API's point of view.**
   ```bash
   kubectl -n $NS port-forward svc/ib-status-api 8000:80 &
   curl -s localhost:8000/readyz; curl -s localhost:8000/api/status | jq .
   ```

## 2. Roll back a Helm release

```bash
helm -n $NS history ib-status                  # find the last good REVISION
helm -n $NS rollback ib-status <REVISION> --wait --timeout 10m
kubectl -n $NS rollout status deploy/ib-status-api
scripts/smoke-test.sh http://<ingress> <host>
```

- Rollback restores the previous manifests and image tag. It does **not** downgrade the database
  schema. Migrations are written to be backward compatible (expand/contract), so the old code works
  with the new schema.
- If a migration itself must be reverted, run it explicitly before the rollback, using the *new*
  image (which contains the migration):
  ```bash
  kubectl -n $NS run alembic-downgrade --rm -it --restart=Never \
    --image=ghcr.io/israelb014/ib-status-api:<new-sha> \
    --overrides='{"spec":{"containers":[{"name":"m","image":"ghcr.io/israelb014/ib-status-api:<new-sha>","command":["alembic","downgrade","-1"],"env":[{"name":"DB_HOST","value":"ib-status-postgresql"},{"name":"DB_PASSWORD_FILE","value":"/s/password"}],"volumeMounts":[{"name":"s","mountPath":"/s"}]}],"volumes":[{"name":"s","secret":{"secretName":"ib-status-db"}}]}}' \
    -l app.kubernetes.io/name=ib-status,app.kubernetes.io/instance=ib-status,app.kubernetes.io/component=migrate
  ```
  The `component=migrate` labels make the `ib-status-migrate` NetworkPolicy apply to the pod, which
  lets it reach Postgres.
- If Terraform manages the release, pin the old tag there as well
  (`terraform apply -var image_tag=<old-sha>`). Otherwise the next apply rolls forward again.

## 3. Rotate the DB password

The password lives in the Secret `ib-status-db`, under the keys `password` (app user `ibstatus`) and
`postgres-password` (admin). Terraform creates it from `random_password`.

1. **Generate a new password and change it in Postgres first.** The old password still works until the
   pods restart.
   ```bash
   NEW=$(openssl rand -hex 24)
   ADMIN=$(kubectl -n $NS get secret ib-status-db -o jsonpath='{.data.postgres-password}' | base64 -d)
   kubectl -n $NS exec -i statefulset/ib-status-postgresql -- \
     env PGPASSWORD="$ADMIN" psql -U postgres -c "ALTER USER ibstatus WITH PASSWORD '$NEW';"
   ```
2. **Update the Secret.**
   - With Terraform (the normal way), replace the generated value and apply:
     ```bash
     cd infra/terraform
     terraform apply -replace=random_password.db_user -var image_tag=<current-sha>
     ```
     Then run step 1 again with the value Terraform generated:
     ```bash
     terraform state show -show-sensitive random_password.db_user
     ```
     Or, in this order: apply, read the new value, `ALTER USER`.
   - By hand (break-glass):
     ```bash
     kubectl -n $NS patch secret ib-status-db -p "{\"stringData\":{\"password\":\"$NEW\"}}"
     ```
3. **Restart the consumers** so they read the new file (the Secret is mounted, so kubelet refreshes it,
   but open connections keep the old credentials):
   ```bash
   kubectl -n $NS rollout restart deploy/ib-status-api deploy/ib-status-worker
   kubectl -n $NS rollout status deploy/ib-status-api
   curl -s -H "Host: <host>" http://<ingress>/readyz      # {"database":"up"}
   ```
4. Rotating the **admin** password works the same way, with `ALTER USER postgres` and the
   `postgres-password` key (`random_password.db_admin`).

## 4. Add a monitored target

1. Add it in **both** places, with the same `id`. The id must be lowercase, `[a-z0-9-]` and unique:
   - [`config/targets.yaml`](../config/targets.yaml) (docker compose, unit tests);
   - `targets:` in [`deploy/helm/ib-status/values.yaml`](../deploy/helm/ib-status/values.yaml) (Kubernetes).

   ```yaml
   - id: my-site
     name: My Site
     url: https://example.com
   ```
   Internationalized domains must be in punycode:
   `python3 -c "print('דוגמה.ישראל'.encode('idna').decode())"`.
2. Run `make test`. `test_repo_targets_file_is_valid` validates the file.
3. Open a PR. CI runs and, after the merge, `e2e.yml` checks that the new target has results.
4. Deploy (`terraform apply` or `helm upgrade`). The ConfigMap checksum annotation restarts the worker,
   the new target appears within one check interval (60 seconds), and its metrics appear on the next
   Prometheus scrape.

Removing a target marks it inactive. Its history is kept, but it disappears from `/api/status` and
`/metrics`.
