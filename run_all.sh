#!/usr/bin/env bash
# run_all.sh - sets up the full VCC demo environment
# usage:
#   ./run_all.sh              - full setup + demo
#   ./run_all.sh --skip-gcp  - local containers only
#   ./run_all.sh --demo       - re-run stress test (containers already up)
#   ./run_all.sh --cleanup    - tear everything down

set -euo pipefail

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; CYAN='\033[0;36m'; NC='\033[0m'

log()  { echo -e "${CYAN}[*]${NC} $*"; }
ok()   { echo -e "${GREEN}[+]${NC} $*"; }
warn() { echo -e "${YELLOW}[!]${NC} $*"; }
die()  { echo -e "${RED}[x]${NC} $*"; exit 1; }

run_with_timeout() {
  local secs="$1"; shift
  perl -e "alarm $secs; exec @ARGV" -- "$@"
}

gcloud_safe() {
  run_with_timeout 15 gcloud "$@" 2>/dev/null
}

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

SKIP_GCP=false
CLEANUP_ONLY=false
DEMO_ONLY=false
GCP_PROJECT_ID=""
CONTAINER="vcc-flask-app"

for arg in "$@"; do
  case "$arg" in
    --skip-gcp)    SKIP_GCP=true ;;
    --cleanup)     CLEANUP_ONLY=true ;;
    --demo)        DEMO_ONLY=true ;;
    --project=*)   GCP_PROJECT_ID="${arg#*=}" ;;
    *)             warn "unknown arg: $arg" ;;
  esac
done

# cleanup mode
if $CLEANUP_ONLY; then
  echo "--- cleanup ---"
  docker compose down -v 2>/dev/null || warn "no containers to stop"
  if ! $SKIP_GCP && command -v gcloud &>/dev/null; then
    run_with_timeout 30 python3 scripts/autoscaler.py --action teardown 2>/dev/null \
      || warn "teardown failed or timed out"
  fi
  ok "done"
  exit 0
fi

# demo-only mode
if $DEMO_ONLY; then
  echo "--- re-running stress demo ---"
  docker ps --format '{{.Names}}' 2>/dev/null | grep -q "$CONTAINER" \
    || die "containers not running, do ./run_all.sh first"

  GCP_PROJECT_ID=$(python3 -c "
import re
txt = open('scripts/autoscaler.py').read()
m = re.search(r'GCP_PROJECT = \"(.+?)\"', txt)
print(m.group(1) if m else '')
" 2>/dev/null || echo "")

  GCP_VM_IP=$(gcloud_safe compute instances list \
    --project="$GCP_PROJECT_ID" \
    --filter="tags.items=http-server status=RUNNING" \
    --format="value(networkInterfaces[0].accessConfigs[0].natIP)" \
    | head -1 || echo "")

  [ -z "$GCP_VM_IP" ] && die "no running GCP VM found, run ./run_all.sh first"

  ok "GCP VM: $GCP_VM_IP"
  python3 monitoring/monitor.py --project="$GCP_PROJECT_ID" --interval 15 &
  MONITOR_PID=$!

  curl -s -X POST "http://${GCP_VM_IP}:5000/stress/start?threads=50" | python3 -m json.tool \
    || warn "could not reach GCP VM"

  for i in $(seq 1 6); do
    sleep 15
    echo "[$i/6] GCP instances:"
    gcloud_safe compute instances list \
      --project="$GCP_PROJECT_ID" --filter="tags.items=http-server" \
      --format="table(name,status,networkInterfaces[0].accessConfigs[0].natIP)" || true
  done

  curl -s -X POST "http://${GCP_VM_IP}:5000/stress/stop" | python3 -m json.tool || true
  kill $MONITOR_PID 2>/dev/null || true
  ok "demo done"
  exit 0
fi

# ---- STEP 1: check prerequisites ----
echo ""
echo "--- step 1: checking prerequisites ---"

missing=()
command -v docker  &>/dev/null && ok "docker found" || missing+=("docker")
command -v python3 &>/dev/null && ok "python3 found" || missing+=("python3")
command -v curl    &>/dev/null && ok "curl found"    || missing+=("curl")
! $SKIP_GCP && { command -v gcloud &>/dev/null && ok "gcloud found" || missing+=("gcloud"); }

[ ${#missing[@]} -gt 0 ] && die "missing: ${missing[*]}"

docker info &>/dev/null || die "docker not running, start Docker Desktop"
docker compose version &>/dev/null || die "docker compose not found"
ok "all good"

# ---- STEP 2: start containers ----
echo ""
echo "--- step 2: starting docker containers ---"
docker compose up -d --build
ok "containers started"

# ---- STEP 3: wait for services ----
echo ""
echo "--- step 3: waiting for services ---"

wait_for() {
  local name="$1" url="$2"
  for i in $(seq 1 20); do
    curl -sf -o /dev/null --max-time 3 "$url" 2>/dev/null && ok "$name up" && return 0
    sleep 3
  done
  warn "$name not responding after 60s"
  return 1
}

wait_for "flask app"     "http://localhost:5050/"
wait_for "prometheus"    "http://localhost:9090/-/healthy"
wait_for "node exporter" "http://localhost:9100/metrics"
wait_for "grafana"       "http://localhost:3030/api/health"

echo ""
log "flask response:"
curl -s http://localhost:5050/ | python3 -m json.tool 2>/dev/null || warn "can't reach flask"
echo ""
docker compose ps

# ---- STEP 4: GCP setup ----
if $SKIP_GCP; then
  echo ""
  warn "skipping GCP (--skip-gcp)"
else
  echo ""
  echo "--- step 4: setting up GCP ---"

  if [ -z "$GCP_PROJECT_ID" ]; then
    GCP_PROJECT_ID=$(python3 -c "
import re
txt = open('scripts/autoscaler.py').read()
m = re.search(r'GCP_PROJECT = \"(.+?)\"', txt)
print(m.group(1) if m else '')
" 2>/dev/null || echo "")
  fi

  if [ -z "$GCP_PROJECT_ID" ]; then
    warn "could not read GCP project from autoscaler.py, skipping GCP"
    SKIP_GCP=true
  else
    ok "project: $GCP_PROJECT_ID"
  fi

  if ! $SKIP_GCP; then
    gcloud_safe auth list --filter="status:ACTIVE" --format="value(account)" | grep -q "@" \
      || { warn "not authenticated, run: gcloud auth login"; SKIP_GCP=true; }
  fi

  if ! $SKIP_GCP; then
    gcloud_safe config set project "$GCP_PROJECT_ID" 2>/dev/null || true
    gcloud_safe services enable compute.googleapis.com --project="$GCP_PROJECT_ID" 2>/dev/null \
      || log "compute API already enabled"

    log "creating MIG with autoscaling (min=1 max=5 cpu>75%)..."
    python3 scripts/autoscaler.py --action setup \
      && ok "GCP MIG ready" || warn "MIG setup had issues, check above"

    log "starting prometheus target updater in background..."
    pkill -f update_targets.py 2>/dev/null || true
    nohup python3 monitoring/update_targets.py --watch --interval 20 >> /tmp/update_targets.log 2>&1 &
    ok "target updater running (log: /tmp/update_targets.log)"
  fi
fi

# ---- STEP 5: run demo ----
echo ""
echo "--- step 5: stress demo ---"
GCP_VM_IP=""

if ! $SKIP_GCP; then
  GCP_VM_IP=$(gcloud_safe compute instances list \
    --project="$GCP_PROJECT_ID" \
    --filter="tags.items=http-server status=RUNNING" \
    --format="value(networkInterfaces[0].accessConfigs[0].natIP)" \
    | head -1 || echo "")

  if [ -z "$GCP_VM_IP" ]; then
    warn "no running GCP VM yet, waiting 30s..."
    sleep 30
    GCP_VM_IP=$(gcloud_safe compute instances list \
      --project="$GCP_PROJECT_ID" \
      --filter="tags.items=http-server status=RUNNING" \
      --format="value(networkInterfaces[0].accessConfigs[0].natIP)" \
      | head -1 || echo "")
  fi

  if [ -n "$GCP_VM_IP" ]; then
    ok "GCP VM IP: $GCP_VM_IP"

    log "waiting for app to be ready on GCP VM..."
    for i in $(seq 1 10); do
      curl -sf --max-time 3 "http://${GCP_VM_IP}:5000/" &>/dev/null && ok "app reachable" && break
      echo "  attempt $i/10, waiting 10s..."
      sleep 10
    done

    log "starting stress (50 threads)..."
    curl -s -X POST "http://${GCP_VM_IP}:5000/stress/start?threads=50" \
      | python3 -m json.tool || warn "stress request failed"

    log "watching GCP autoscaler for 90s..."
    for i in $(seq 1 6); do
      sleep 15
      echo "[$i/6] GCP VMs:"
      gcloud_safe compute instances list \
        --project="$GCP_PROJECT_ID" --filter="tags.items=http-server" \
        --format="table(name,status,networkInterfaces[0].accessConfigs[0].natIP)" || true
    done

    log "stopping stress..."
    curl -s -X POST "http://${GCP_VM_IP}:5000/stress/stop" | python3 -m json.tool || true

  else
    warn "no GCP VM IP found, skipping stress"
  fi
else
  log "GCP not set up, skipping cloud demo"
fi

# ---- STEP 6: verify cloud ----
echo ""
if ! $SKIP_GCP; then
  echo "--- step 6: cloud verification ---"
  gcloud_safe compute instance-groups managed describe vcc-app-mig \
    --zone=us-central1-a --project="$GCP_PROJECT_ID" \
    --format="table(name,zone,targetSize,status.isStable)" 2>/dev/null || warn "timed out"
  echo ""
  gcloud_safe compute instances list --project="$GCP_PROJECT_ID" || warn "timed out"
fi

# ---- STEP 7: summary ----
echo ""
echo "--- done ---"
echo ""
echo "local services:"
echo "  flask   → http://localhost:5050"
echo "  prom    → http://localhost:9090"
echo "  grafana → http://localhost:3030  (admin/admin)"
echo "  nodes   → http://localhost:9100/metrics"
echo ""
echo "handy commands:"
echo "  docker compose ps"
echo "  docker compose logs -f flask-app"
echo "  ./run_all.sh --demo      # re-run stress"
echo "  ./run_all.sh --cleanup   # tear down"
if ! $SKIP_GCP && [ -n "$GCP_PROJECT_ID" ]; then
  echo ""
  echo "GCP (project: $GCP_PROJECT_ID):"
  echo "  gcloud compute instances list"
  echo "  python3 scripts/autoscaler.py --action reset   # force scale-in"
fi
