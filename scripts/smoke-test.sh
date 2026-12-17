#!/usr/bin/env bash
# Smoke tests through the ingress. Usage: scripts/smoke-test.sh [base_url] [host_header]
set -euo pipefail

BASE="${1:-http://localhost}"
HOST="${2:-ib-status.localtest.me}"
TARGETS_FILE="${TARGETS_FILE:-config/targets.yaml}"
DEADLINE_SECONDS="${DEADLINE_SECONDS:-180}"

curl_() { curl -fsS --max-time 10 -H "Host: ${HOST}" "$@"; }
pass() { printf '  \033[32mPASS\033[0m %s\n' "$1"; }
fail() { printf '  \033[31mFAIL\033[0m %s\n' "$1"; exit 1; }

echo "Smoke testing ${BASE} (Host: ${HOST})"

# Ingress and API may need a few seconds after rollout.
for _ in $(seq 1 30); do
  if curl_ -o /dev/null "${BASE}/healthz" 2>/dev/null; then break; fi
  sleep 2
done

[[ "$(curl_ "${BASE}/healthz")" == *'"ok"'* ]] && pass "/healthz" || fail "/healthz"
[[ "$(curl_ "${BASE}/readyz")" == *'"database":"up"'* ]] && pass "/readyz (database up)" || fail "/readyz"
# Capture bodies before grepping: with pipefail, `curl | grep -q` can fail on SIGPIPE.
page=$(curl_ "${BASE}/")
grep -q "<title>IB Status</title>" <<<"${page}" && pass "dashboard served by web" || fail "dashboard"

expected_ids=$(python3 -c "import sys,yaml;print(' '.join(t['id'] for t in yaml.safe_load(open(sys.argv[1]))['targets']))" "${TARGETS_FILE}")
echo "  expecting targets: ${expected_ids}"

start=$(date +%s)
while true; do
  body=$(curl_ "${BASE}/api/status" || echo '[]')
  missing=$(python3 - "$body" ${expected_ids} <<'PY'
import json, sys
data = {t["id"]: t for t in json.loads(sys.argv[1])}
print(" ".join(i for i in sys.argv[2:] if i not in data or data[i].get("checked_at") is None))
PY
)
  if [[ -z "${missing}" ]]; then
    pass "/api/status lists all targets with at least one result ($(( $(date +%s) - start ))s)"
    break
  fi
  if (( $(date +%s) - start > DEADLINE_SECONDS )); then
    echo "${body}"
    fail "targets without results after ${DEADLINE_SECONDS}s: ${missing}"
  fi
  sleep 5
done

echo "${body}" | python3 -c "
import json,sys
for t in json.load(sys.stdin):
    print(f\"    {t['id']:<14} up={t['up']!s:<5} http={t['status_code']!s:<4} latency={t['latency_ms']}ms cert_days={t['cert_days_left']}\")"

first_id=${expected_ids%% *}
hist=$(curl_ "${BASE}/api/history/${first_id}?hours=24")
grep -q '"results"' <<<"${hist}" && pass "/api/history/${first_id}" || fail "/api/history"

metrics=$(curl_ "${BASE}/metrics")
for m in ibstatus_target_up ibstatus_checks_total ibstatus_check_latency_seconds_bucket \
         ibstatus_check_latency_seconds_sum ibstatus_check_latency_seconds_count; do
  grep -q "^${m}{" <<<"${metrics}" && pass "/metrics has ${m}" || fail "/metrics missing ${m}"
done

echo "All smoke tests passed."
