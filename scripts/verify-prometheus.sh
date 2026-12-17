#!/usr/bin/env bash
# Verifies that kube-prometheus-stack discovered the ib-status ServiceMonitor
# and that the api targets are healthy. Requires kubectl access to the cluster.
set -euo pipefail

NS="${MONITORING_NAMESPACE:-monitoring}"
SVC="${PROMETHEUS_SERVICE:-kps-prometheus}"
PORT=19090
DEADLINE_SECONDS="${DEADLINE_SECONDS:-240}"

kubectl -n ib-status get servicemonitor ib-status-api
kubectl -n "${NS}" port-forward "svc/${SVC}" "${PORT}:9090" >/tmp/pf-prometheus.log 2>&1 &
PF=$!
trap 'kill ${PF} 2>/dev/null || true' EXIT
sleep 3

start=$(date +%s)
while true; do
  targets=$(curl -fsS "http://127.0.0.1:${PORT}/api/v1/targets?state=active" || echo '{}')
  result=$(python3 - "$targets" <<'PY'
import json, sys
data = json.loads(sys.argv[1] or "{}").get("data", {}).get("activeTargets", [])
ours = [t for t in data if "ib-status-api" in t.get("scrapePool", "")]
up = [t for t in ours if t.get("health") == "up"]
print(f"{len(up)}/{len(ours)}")
PY
)
  echo "  ib-status-api scrape targets up: ${result}"
  if [[ "${result}" != 0/* && "${result%%/*}" == "${result##*/}" ]]; then break; fi
  if (( $(date +%s) - start > DEADLINE_SECONDS )); then
    echo "Prometheus is not scraping ib-status-api"; exit 1
  fi
  sleep 10
done

for _ in $(seq 1 12); do
  query=$(curl -fsS --get "http://127.0.0.1:${PORT}/api/v1/query" --data-urlencode 'query=count(ibstatus_target_up)')
  echo "  count(ibstatus_target_up) -> ${query}"
  if python3 -c "import json,sys; r=json.loads(sys.argv[1])['data']['result']; sys.exit(0 if r and float(r[0]['value'][1])>0 else 1)" "${query}"; then
    ok=1; break
  fi
  sleep 10
done
[[ "${ok:-0}" == 1 ]] || { echo "ibstatus_target_up not found in Prometheus"; exit 1; }
echo "Prometheus is scraping the ib-status API via its ServiceMonitor."
