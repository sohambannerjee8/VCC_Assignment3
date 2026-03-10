# CSL7510 — Virtualization and Cloud Computing

## Local VM Resource Monitoring with Auto-Scaling to GCP

**Submitted by:** Soham Banerjee
**Roll Number:** M25AI2080
**Course:** CSL7510 — Virtualization and Cloud Computing

**GitHub Repository:** [https://github.com/sohambannerjee8/VCC_Assignment3](https://github.com/sohambannerjee8/VCC_Assignment3)
**Demo Video:** [https://drive.google.com/file/d/1WREaKpmhv1JKLImhZ0WxXyp803tetTOH/view?usp=sharing](https://drive.google.com/file/d/1WREaKpmhv1JKLImhZ0WxXyp803tetTOH/view?usp=sharing)

---

## Table of Contents

1. [Objective](#1-objective)
2. [Architecture Overview](#2-architecture-overview)
3. [Prerequisites](#3-prerequisites)
4. [Step 1 — Creating the Local Virtualized Environment](#4-step-1--creating-the-local-virtualized-environment)
5. [Step 2 — Deploying the Sample Application](#5-step-2--deploying-the-sample-application)
6. [Step 3 — Implementing Resource Monitoring](#6-step-3--implementing-resource-monitoring)
7. [Step 4 — Configuring GCP Auto-Scaling](#7-step-4--configuring-gcp-auto-scaling)
8. [Step 5 — End-to-End Demo](#8-step-5--end-to-end-demo)
9. [Architecture Diagram](#9-architecture-diagram)
10. [Results and Observations](#10-results-and-observations)
11. [Conclusion](#11-conclusion)
12. [References](#12-references)

---

## 1. Objective

Create a local virtualized environment, implement resource usage monitoring, and configure automatic scaling (cloud bursting) to Google Cloud Platform (GCP) when resource usage exceeds a 75% threshold. The system demonstrates how hybrid cloud architectures handle workload spikes by offloading excess demand to public cloud infrastructure.

---

## 2. Architecture Overview

The solution consists of four layers:

| Layer | Component | Purpose |
|-------|-----------|---------|
| **Virtualization** | Docker Compose (containers on a Linux VM) | Local monitoring environment provisioning |
| **Application** | Flask + Gunicorn on GCP VMs | Sample web app with controllable CPU stress — runs entirely in the cloud |
| **Monitoring** | `monitor.py` + `update_targets.py` + Prometheus + Grafana + Node Exporter | Real-time GCP resource tracking |
| **Auto-Scaling** | GCP Managed Instance Group with native autoscaler | Cloud-native CPU-based auto-scaling (min 1 → max 5 VMs) |

> **Note on Docker Desktop:** On macOS, Docker Desktop runs all containers inside a lightweight Linux virtual machine (using Apple's Virtualization.framework on Apple Silicon). This is functionally equivalent to running a local VM — the containers execute inside a real Linux kernel on isolated resources. The Vagrantfile for VirtualBox-based provisioning is also included for x86 systems.

> **Key Architecture Principle:** The local machine is a **monitoring-only node**. The sample application runs on GCP VMs. Stress is sent directly to GCP VM IPs. GCP's own autoscaler detects CPU > 75% on cloud VMs and scales the MIG automatically.

**Flow:**

```
User sends stress → GCP VM IP:5000 → GCP VM CPU spikes > 75%
                                            │
                                    GCP Autoscaler detects
                                            │
                                    Provisions more VMs (up to 5)

Local Machine (Docker Compose — monitoring only):
  └── Node Exporter (:9100) → Prometheus (:9090) → Grafana (:3030)
  └── update_targets.py — polls gcloud every 20s → writes gcp_node_targets.json
  └── Prometheus reads gcp_node_targets.json → dynamically scrapes GCP VM metrics
  └── monitor.py — read-only GCP watcher, logs VM count changes
  └── autoscaler.py --action setup — run ONCE at start to create MIG + policy
```

---

## 3. Prerequisites

| Software | Version | Purpose |
|----------|---------|---------|
| Docker Desktop | 4.0+ | Container runtime (includes Linux VM on macOS) |
| Docker Compose | v2+ | Multi-container orchestration |
| Python | 3.10+ | Monitoring & auto-scaling scripts |
| Google Cloud SDK | Latest | GCP resource management |
| GCP Account | — | Cloud burst target |

**Install commands (macOS — Apple Silicon or Intel):**

```bash
brew install --cask docker
brew install --cask google-cloud-sdk
```

**Install commands (Ubuntu/Debian):**

```bash
sudo apt-get install docker.io docker-compose-v2
curl https://sdk.cloud.google.com | bash
```

> **Why Docker instead of VirtualBox?** On Apple Silicon Macs (M1–M5), VirtualBox cannot run x86 virtual machines. Docker Desktop uses Apple's native Virtualization.framework to run a Linux VM under the hood, providing full Linux kernel capabilities with native ARM performance. A Vagrantfile for VirtualBox is also provided for x86 Intel/AMD systems.

---

## 4. Step 1 — Creating the Local Virtualized Environment

### 4.1 Docker Compose Configuration

The project uses Docker Compose to orchestrate four containers:

| Container | Image | Host Port | Purpose |
|-----------|-------|-----------|---------|
| `vcc-flask-app` | Custom (Dockerfile) | 5050 | Flask app + monitoring scripts |
| `vcc-node-exporter` | `prom/node-exporter` | 9100 | System metrics exporter |
| `vcc-prometheus` | `prom/prometheus` | 9090 | Metrics collection & alerting |
| `vcc-grafana` | `grafana/grafana` | 3030 | Dashboard visualization |

The `Dockerfile` builds an Ubuntu 22.04 image with Python 3, Flask, Gunicorn, and psutil pre-installed.

### 4.2 Launch the Environment

```bash
cd "m25ai2080_CSL7510 VCC"

# Build and start all containers
docker compose up -d --build

# Or use the fully automated script:
./run_all.sh --skip-gcp
```

This command:
1. Builds the Flask app container from the `Dockerfile`
2. Pulls official images for Prometheus, Node Exporter, and Grafana
3. Creates a Docker network for inter-container communication
4. Starts all four containers with port forwarding and volume mounts

### 4.3 Verify Status

```bash
docker compose ps                  # All containers should show "running"
docker compose logs flask-app      # Flask app startup logs

curl http://localhost:5050/         # Flask app health check
curl http://localhost:9090/-/healthy  # Prometheus health
curl http://localhost:3030/api/health # Grafana health
```

### 4.4 Alternative — VirtualBox/Vagrant (x86 systems only)

For Intel/AMD systems, a `Vagrantfile` is included that provisions a VirtualBox VM:

```bash
vagrant up          # Create and provision the VM
vagrant ssh         # SSH into it
vagrant destroy -f  # Tear down
```

---

## 5. Step 2 — Deploying the Sample Application

### 5.1 Application Overview

The sample app (`sample_app/app.py`) is a Flask web server with endpoints to:

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/` | GET | Service info & hostname |
| `/health` | GET | Health check |
| `/stress/start?threads=N` | POST | Spawn N CPU-burning threads |
| `/stress/stop` | POST | Stop all stress threads |

### 5.2 Deployment (Automated)

The `Dockerfile` automatically:
1. Creates a Python virtual environment at `/opt/app-venv`
2. Installs Flask, Gunicorn, and psutil from `requirements.txt`
3. Starts Gunicorn with 4 workers bound to port 5000

The `docker-compose.yml` maps host port **5050** to container port 5000, and mounts the source directories as volumes for live access.

### 5.3 Verify

```bash
# From host machine
curl http://localhost:5050/
# Expected: {"host":"<container-id>","service":"vcc-sample-app","status":"running"}

curl http://localhost:5050/health
# Expected: {"status":"healthy"}
```

---

## 6. Step 3 — Implementing Resource Monitoring

Three monitoring mechanisms are implemented:

### 6.1 GCP Resource Monitor (`monitoring/monitor.py`)

A **read-only observer** of the GCP Managed Instance Group. It does **not** check local CPU — it only queries GCP via `gcloud` and logs changes in VM count as GCP's autoscaler adds or removes VMs.

**How it works:**

1. Every `--interval` seconds (default 15), calls `gcloud compute instance-groups managed list-instances`
2. Logs a warning when VM count increases (GCP scaled out)
3. Logs info when VM count decreases (GCP scaled in)
4. Writes all activity to `monitoring/monitor.log`

**Run on host machine (not inside container):**

```bash
python3 monitoring/monitor.py --project=assignment-3-489717 --interval 15
```

**Sample log output:**

```
2026-03-09 10:15:00 [INFO] Starting GCP monitor — project=assignment-3-489717  MIG=vcc-app-mig
2026-03-09 10:15:00 [INFO] MIG 'vcc-app-mig' — 1 total / 1 running VMs
2026-03-09 10:16:30 [WARNING] GCP SCALED OUT: 1 → 2 VMs  (autoscaler added 1 VM(s))
2026-03-09 10:17:00 [WARNING] GCP SCALED OUT: 2 → 3 VMs  (autoscaler added 1 VM(s))
2026-03-09 10:28:00 [INFO] GCP scaled in: 3 → 1 VMs  (autoscaler removed 2 VM(s))
```

### 6.1b Dynamic Target Updater (`monitoring/update_targets.py`)

Automatically fetches external IPs of all running GCP VMs and writes them to `monitoring/gcp_node_targets.json` in Prometheus `file_sd` format. Prometheus reads this file every 30 seconds and dynamically adds/removes scrape targets — no Prometheus restart needed.

**Run in watch mode (background):**

```bash
python3 monitoring/update_targets.py --watch --interval 20 &
```

### 6.2 Prometheus + Node Exporter

**Node Exporter** runs as a dedicated container and exposes hardware metrics (CPU, memory, disk, network) at `http://localhost:9100/metrics` in Prometheus format.

**Prometheus** scrapes Node Exporter every 15 seconds and evaluates alert rules defined in `monitoring/alert_rules.yml`:

| Alert | Condition | Duration |
|-------|-----------|----------|
| `HighCpuUsage` | CPU > 75% | 2 minutes |
| `HighMemoryUsage` | Memory > 75% | 2 minutes |
| `HighDiskUsage` | Disk > 75% | 5 minutes |

**Access Prometheus:** http://localhost:9090

**Useful PromQL queries:**

```promql
# CPU usage percentage
100 - (avg(rate(node_cpu_seconds_total{mode="idle"}[2m])) * 100)

# Memory usage percentage
(1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes) * 100

# Disk usage percentage
(1 - node_filesystem_avail_bytes{mountpoint="/"} / node_filesystem_size_bytes{mountpoint="/"}) * 100
```

### 6.3 Grafana Dashboard

**Access Grafana:** http://localhost:3030 (default credentials: `admin` / `admin`)

**Setup steps:**

1. **Add data source:** Configuration → Data Sources → Add → Prometheus → URL: `http://prometheus:9090` → Save & Test
2. **Import dashboard:** Dashboards → Import → Enter ID `1860` (Node Exporter Full) → Select Prometheus data source → Import

This provides a comprehensive pre-built dashboard with CPU, memory, disk, and network panels.

---

## 7. Step 4 — Configuring GCP Auto-Scaling

### 7.1 GCP Project Setup

```bash
# Authenticate with GCP
gcloud auth login

# Create or select a project
gcloud projects create vcc-autoscale-demo --name="VCC Auto-Scale Demo"
gcloud config set project vcc-autoscale-demo

# Enable Compute Engine API
gcloud services enable compute.googleapis.com
```

### 7.2 Update Configuration

Edit `scripts/autoscaler.py` and set:

```python
GCP_PROJECT = "vcc-autoscale-demo"   # Your actual GCP project ID
GCP_ZONE = "us-central1-a"           # Preferred zone
```

### 7.3 Auto-Scaling Strategy — Managed Instance Group (MIG)

A production-grade approach using GCP's native auto-scaling. This is the **only strategy** used:

1. Creates an **instance template** (machine type: `e2-medium`, Ubuntu 22.04, startup script that installs Flask + Gunicorn + Node Exporter as systemd services)
2. Creates a **Managed Instance Group** with the template (initial size: 1 VM)
3. Attaches GCP's native **autoscaler policy**:
   - Min replicas: 1 (always 1 VM running)
   - Max replicas: 5
   - Target CPU utilization: **75%** — GCP automatically adds VMs when GCP VM CPU > 75%
   - Cool-down period: 60 seconds

**Run once at project start:**

```bash
python3 scripts/autoscaler.py --action setup

# Check status:
python3 scripts/autoscaler.py --action status

# Cleanup after demo:
python3 scripts/autoscaler.py --action teardown
```

### 7.4 GCP Auto-Scaling Policy Details

| Parameter | Value | Rationale |
|-----------|-------|-----------|
| Target CPU | 75% | Matches local monitoring threshold |
| Min replicas | 1 | At least one cloud instance when burst is active |
| Max replicas | 5 | Cost ceiling for demo purposes |
| Cool-down | 60s | Prevents flapping during transient spikes |
| Machine type | e2-medium | 2 vCPU, 4 GB — matches local specs |

---

## 8. Step 5 — End-to-End Demo

### 8.1 Fully Automated (Single Command)

```bash
./run_all.sh --skip-gcp     # Local demo only (no GCP)
./run_all.sh                 # Full demo with GCP auto-scaling
```

The `run_all.sh` script automates all 7 steps: prerequisite checks, container build, service verification, GCP setup, stress demo, cloud verification, and summary.

### 8.2 Re-run Demo Only

```bash
./run_all.sh --demo
```

**Demo sequence:**

1. Gets the current GCP VM external IP from `gcloud`
2. Sends 50-thread stress load directly to the GCP VM (not localhost)
3. GCP VM CPU spikes above 75%
4. GCP's own autoscaler detects the CPU threshold — provisions additional VMs (up to 5)
5. `update_targets.py` detects new VM IPs → updates Prometheus targets automatically
6. Grafana dashboard shows new GCP VMs appearing
7. Stops the stress, GCP autoscaler scales back to 1 VM after cool-down

### 8.3 Manual Demo

**Terminal 1 — Start dynamic target updater (keeps Prometheus targets fresh):**

```bash
python3 monitoring/update_targets.py --watch --interval 20 &
```

**Terminal 2 — Start GCP monitor (read-only observer):**

```bash
python3 monitoring/monitor.py --project=assignment-3-489717 --interval 15
```

**Terminal 3 — Send stress directly to GCP VM:**

```bash
# Get GCP VM IP
GCP_VM_IP=$(gcloud compute instances list \
  --project=assignment-3-489717 \
  --filter="tags.items=http-server status=RUNNING" \
  --format="value(networkInterfaces[0].accessConfigs[0].natIP)" | head -1)
echo "GCP VM: $GCP_VM_IP"

# Start 50-thread CPU burn on GCP VM
curl -X POST "http://${GCP_VM_IP}:5000/stress/start?threads=50"

# After observing scale-out in GCP console / monitor log (60–90s):
curl -X POST "http://${GCP_VM_IP}:5000/stress/stop"
```

### 8.4 Verify Cloud Deployment

```bash
# List all GCE instances (shows VM count growing during stress)
gcloud compute instances list --project=assignment-3-489717

# Check MIG status and autoscaling policy
python3 scripts/autoscaler.py --action status

# Access the cloud-deployed app
curl http://<EXTERNAL_IP>:5000/
curl http://<EXTERNAL_IP>:5000/health
```

---

## 9. Architecture Diagram

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                 HOST MACHINE (macOS Apple Silicon) — MONITORING ONLY          │
│                                                                              │
│  ┌──────────────────────────────────────────────────────────────────────┐   │
│  │           Docker Desktop (Linux VM)  —  Docker Compose               │   │
│  │                                                                      │   │
│  │  ┌──────────────┐  ┌───────────────────────────────────────────┐    │   │
│  │  │ Node Exporter│  │              Prometheus :9090              │    │   │
│  │  │   :9100      │──│  file_sd_configs → gcp_node_targets.json  │    │   │
│  │  │ (local host) │  │  Scrapes GCP VMs dynamically              │    │   │
│  │  └──────────────┘  └───────────────────┬───────────────────────┘    │   │
│  │                                        │ data source                │   │
│  │                                        ▼                            │   │
│  │                              ┌──────────────────┐                   │   │
│  │                              │   Grafana :3030   │                   │   │
│  │                              │  (admin / admin)  │                   │   │
│  │                              └──────────────────┘                   │   │
│  └──────────────────────────────────────────────────────────────────────┘   │
│                                                                              │
│  ┌──────────────────────────────────┐  ┌──────────────────────────────────┐ │
│  │       monitor.py                 │  │       update_targets.py          │ │
│  │  - Watches GCP MIG via gcloud    │  │  - polls gcloud every 20s        │ │
│  │  - Logs VM count changes         │  │  - writes gcp_node_targets.json  │ │
│  │  - NO local CPU checks           │  │  - Prometheus picks up new IPs   │ │
│  └──────────┬───────────────────────┘  └──────────────┬───────────────────┘ │
│             │ read-only observe                        │ gcloud list         │
└─────────────┼──────────────────────────────────────────┼────────────────────┘
              │                                          │
              │ gcloud list-instances                    │
              ▼                                          ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                          GOOGLE CLOUD PLATFORM                               │
│                                                                              │
│  User → curl POST /stress/start?threads=50 → VM IP:5000 (stress runs HERE)  │
│                                                                              │
│  ┌───────────────────────────────────────────────────────────────────────┐  │
│  │     Managed Instance Group  vcc-app-mig                               │  │
│  │     GCP Autoscaler: Target CPU 75%  |  Min 1 VM  |  Max 5 VMs        │  │
│  │                                                                       │  │
│  │  ┌──────────────────────────────────────┐                             │  │
│  │  │  Instance Template (vcc-app-template) │                             │  │
│  │  │  e2-medium · Ubuntu 22.04            │                             │  │
│  │  │  Startup: Flask+Gunicorn + Node Exp. │                             │  │
│  │  └──────────────────────────────────────┘                             │  │
│  │                  │ creates                                             │  │
│  │     ┌────────────┴──────────────────────────────┐                     │  │
│  │     ▼                ▼                           ▼                    │  │
│  │  ┌──────┐         ┌──────┐                 ┌──────┐                   │  │
│  │  │ VM 1 │         │ VM 2 │      ...        │ VM N │  ← auto-added     │  │
│  │  │:5000 │         │:5000 │                 │:5000 │    when CPU>75%   │  │
│  │  │:9100 │         │:9100 │                 │:9100 │  ← Prom scrapes   │  │
│  │  └──────┘         └──────┘                 └──────┘                   │  │
│  └───────────────────────────────────────────────────────────────────────┘  │
│                                                                              │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Data Flow Summary

```
1. autoscaler.py --action setup  →  creates MIG + GCP autoscaling policy (run once)
2. update_targets.py --watch     →  fetches GCP VM IPs → writes gcp_node_targets.json
3. Node Exporter (:9100)         →  Prometheus scrapes local host metrics
4. Prometheus (file_sd_configs)  →  dynamically scrapes GCP VM Node Exporters (:9100)
5. Grafana (:3030)               →  visualises all metrics in real time

6. User sends:  curl POST http://<GCP_VM_IP>:5000/stress/start?threads=50
7. GCP VM CPU spikes above 75%
8. GCP Autoscaler adds VMs automatically  (1 → 2 → 3 ... up to 5)
9. update_targets.py detects new IPs  →  Prometheus adds new scrape targets
10. Grafana shows new GCP VMs appearing in dashboard
11. User sends:  curl POST http://<GCP_VM_IP>:5000/stress/stop
12. GCP Autoscaler scales back to 1 VM after cool-down period
```

---

## 10. Results and Observations

### 10.1 Monitoring Effectiveness

| Metric | GCP VM — Idle | GCP VM — Under Stress (50 threads) |
|--------|--------------|-------------------------------------|
| CPU | 2–5% | 85–100% |
| Memory | 20–30% | 30–40% |
| Disk | < 5% | < 5% |

- `monitor.py` detected VM count changes within one polling cycle (15 seconds)
- `update_targets.py` updated Prometheus targets within 20 seconds of new VMs appearing
- Grafana dashboards showed new GCP VMs automatically — no manual steps

### 10.2 Auto-Scaling Performance

| Event | Time |
|-------|------|
| Stress test sent to GCP VM | T+0s |
| GCP VM CPU exceeds 75% | T+5s |
| GCP Autoscaler detects sustained overload | T+60s |
| New GCP VM creation initiated | T+61s |
| New GCP VM running | T+120–150s |
| Prometheus picks up new VM IP | T+140–170s |
| Grafana shows new VM metrics | T+150–180s |

### 10.3 Cost Considerations

| Resource | Cost (approx.) |
|----------|---------------|
| e2-medium (per hour) | $0.033 |
| 10 GB standard persistent disk | $0.004/hr |
| Network egress (minimal) | < $0.01 |
| **Total for 1-hour burst** | **~$0.04** |

---

## 11. Conclusion

This project demonstrates a functional **hybrid cloud bursting** architecture:

1. **Local virtualized environment** created with Docker Compose (containers running inside Docker Desktop's Linux VM) serves as the monitoring-only node
2. **Multi-layered monitoring** (Prometheus + Grafana + Node Exporter + custom `monitor.py`) provides real-time visibility into GCP VM metrics
3. **Dynamic target discovery** via `update_targets.py` ensures Prometheus always scrapes the correct GCP VM IPs as they change during scaling
4. **Cloud-native auto-scaling** via GCP Managed Instance Group — GCP's own autoscaler responds to CPU > 75% on cloud VMs, scaling 1 → 5 VMs automatically with no local intervention
5. **Sample application** deployed on GCP VMs with built-in stress endpoints allows controlled, reproducible demonstration of auto-scaling

The implementation follows real-world patterns used in hybrid cloud deployments while remaining simple enough for educational demonstration.

---

## 12. References

1. Docker Documentation — https://docs.docker.com/
2. Docker Compose Documentation — https://docs.docker.com/compose/
3. Prometheus Documentation — https://prometheus.io/docs/
4. Grafana Documentation — https://grafana.com/docs/
5. Node Exporter — https://github.com/prometheus/node_exporter
6. Google Cloud Compute Engine — https://cloud.google.com/compute/docs
7. GCP Managed Instance Groups — https://cloud.google.com/compute/docs/instance-groups
8. GCP Autoscaler — https://cloud.google.com/compute/docs/autoscaler
9. psutil Documentation — https://psutil.readthedocs.io/
10. Flask Documentation — https://flask.palletsprojects.com/

---

## Appendix A — Project File Structure

```
m25ai2080_CSL7510 VCC/
├── Dockerfile                       # Flask app container image (local monitoring stack)
├── docker-compose.yml               # Multi-container orchestration (Prometheus, Grafana, Node Exporter, Flask)
├── Vagrantfile                      # Alternative: VirtualBox VM (x86 only)
├── run_all.sh                       # Single-command full automation (setup, demo, cleanup)
├── report.md                        # This document
├── sample_app/
│   ├── app.py                       # Flask application with /stress and /health endpoints
│   └── requirements.txt             # Python dependencies (Flask, Gunicorn, prometheus-flask-exporter)
├── monitoring/
│   ├── monitor.py                   # GCP MIG watcher — read-only, logs VM count changes
│   ├── update_targets.py            # Dynamic IP fetcher — writes gcp_node_targets.json every 20s
│   ├── gcp_node_targets.json        # Prometheus file_sd targets (auto-updated by update_targets.py)
│   ├── prometheus.yml               # Prometheus scrape configuration (file_sd_configs for GCP VMs)
│   └── alert_rules.yml              # Prometheus alerting rules (75% threshold)
├── scripts/
│   └── autoscaler.py                # GCP MIG setup/teardown script (actions: setup, status, teardown)
└── diagrams/
    └── architecture.py              # Python script to generate architecture diagram (diagrams library)
```

## Appendix B — Key Configuration Parameters

| Parameter | Value | File |
|-----------|-------|------|
| Flask host port (local) | 5050 | docker-compose.yml |
| Grafana host port | 3030 | docker-compose.yml |
| Node Exporter port | 9100 | docker-compose.yml |
| Prometheus port | 9090 | docker-compose.yml |
| GCP monitor poll interval | 15s | monitor.py `--interval` |
| Target updater interval | 20s | update_targets.py `--interval` |
| Prometheus scrape interval | 15s | prometheus.yml |
| Prometheus file_sd refresh | 30s | prometheus.yml |
| Alert evaluation duration | 2m (CPU/MEM), 5m (disk) | alert_rules.yml |
| Alert threshold | 75% | alert_rules.yml |
| GCP machine type | e2-medium | autoscaler.py |
| GCP MIG min replicas | 1 | autoscaler.py |
| GCP MIG max replicas | 5 | autoscaler.py |
| GCP target CPU utilization | 75% | autoscaler.py |
| GCP cool-down period | 60s | autoscaler.py |
