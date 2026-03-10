#!/usr/bin/env python3
# manages the GCP Managed Instance Group for the VCC assignment
# GCP autoscaler handles all VM scaling — this script just sets it up

import argparse
import logging
import subprocess
import tempfile
import time

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("gcp-autoscaler")

GCP_PROJECT = "assignment-3-489717"
GCP_ZONE = "us-central1-a"
MACHINE_TYPE = "e2-medium"
IMAGE_FAMILY = "ubuntu-2204-lts"
IMAGE_PROJECT = "ubuntu-os-cloud"
INSTANCE_TEMPLATE = "vcc-app-template"
INSTANCE_GROUP = "vcc-app-mig"
MIN_REPLICAS = 1
MAX_REPLICAS = 5
TARGET_CPU_UTILIZATION = 0.75


STARTUP_SCRIPT = r"""#!/bin/bash
exec > /var/log/startup-script.log 2>&1
set -xe
echo "[startup] BEGIN $(date)"

# pip via get-pip.py, no apt universe needed
curl -fsSL --retry 5 https://bootstrap.pypa.io/get-pip.py -o /tmp/get-pip.py
python3 /tmp/get-pip.py --break-system-packages
python3 -m pip install --break-system-packages --quiet virtualenv
python3 -m virtualenv /opt/app/venv
echo "[startup] venv ready"

/opt/app/venv/bin/pip install --quiet flask gunicorn
echo "[startup] flask+gunicorn installed"

mkdir -p /opt/app
cat > /opt/app/app.py <<'PYEOF'
from flask import Flask, jsonify, request
import threading, os

app = Flask(__name__)
_threads = []
_stop = threading.Event()

def burn():
    while not _stop.is_set():
        _ = sum(i*i for i in range(10000))

@app.get("/")
def index():
    return jsonify({"status": "ok", "host": os.uname().nodename})

@app.get("/health")
def health():
    return jsonify({"status": "healthy"})

@app.post("/stress/start")
def stress_start():
    global _threads
    _stop.clear()
    n = int(request.args.get("threads") or request.args.get("thread") or 8)
    _threads = [threading.Thread(target=burn, daemon=True) for _ in range(n)]
    for t in _threads: t.start()
    return jsonify({"status": "stress started", "threads": n})

@app.post("/stress/stop")
def stress_stop():
    _stop.set()
    return jsonify({"status": "stress stopped"})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
PYEOF

cat > /etc/systemd/system/flask-app.service <<'EOF'
[Unit]
Description=Flask App
After=network.target
[Service]
WorkingDirectory=/opt/app
ExecStart=/opt/app/venv/bin/gunicorn -w 4 -b 0.0.0.0:5000 app:app
Restart=always
RestartSec=3
StandardOutput=journal
StandardError=journal
[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable flask-app
systemctl start flask-app
echo "[startup] flask: $(systemctl is-active flask-app)"

NODE_VER="1.7.0"
curl -fsSL --retry 5 --retry-delay 3 \
    "https://github.com/prometheus/node_exporter/releases/download/v${NODE_VER}/node_exporter-${NODE_VER}.linux-amd64.tar.gz" \
    | tar xz -C /tmp
mv "/tmp/node_exporter-${NODE_VER}.linux-amd64/node_exporter" /usr/local/bin/node_exporter
chmod +x /usr/local/bin/node_exporter
useradd -rs /bin/false node_exporter 2>/dev/null || true

cat > /etc/systemd/system/node_exporter.service <<'EOF'
[Unit]
Description=Prometheus Node Exporter
After=network.target
[Service]
User=node_exporter
ExecStart=/usr/local/bin/node_exporter
Restart=always
RestartSec=3
[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable node_exporter
systemctl start node_exporter
echo "[startup] node_exporter: $(systemctl is-active node_exporter)"
echo "[startup] DONE $(date)"
"""


def run_gcloud(args, check=True):
    cmd = ["gcloud"] + args + [f"--project={GCP_PROJECT}", "--quiet"]
    logger.info("Running: %s", " ".join(cmd))
    result = subprocess.run(cmd, capture_output=True, text=True)
    if check and result.returncode != 0:
        logger.error("error: %s", result.stderr)
        raise RuntimeError(f"gcloud failed: {' '.join(cmd)}")
    return result


def mig_exists():
    r = run_gcloud(["compute", "instance-groups", "managed", "describe", INSTANCE_GROUP, f"--zone={GCP_ZONE}"], check=False)
    return r.returncode == 0


def template_exists():
    r = run_gcloud(["compute", "instance-templates", "describe", INSTANCE_TEMPLATE], check=False)
    return r.returncode == 0


def wait_until_gone(check_fn, label, retries=20, delay=5):
    for i in range(retries):
        if not check_fn():
            logger.info("%s gone", label)
            return
        logger.info("waiting for %s to be deleted... (%d/%d)", label, i + 1, retries)
        time.sleep(delay)
    logger.warning("%s still around after waiting, continuing anyway", label)


def get_mig_size():
    r = run_gcloud(["compute", "instance-groups", "managed", "describe", INSTANCE_GROUP,
                    f"--zone={GCP_ZONE}", "--format=get(targetSize)"], check=False)
    try:
        return int(r.stdout.strip())
    except ValueError:
        return 0


def setup_mig():
    # always recreate template so latest startup script gets used
    if template_exists():
        logger.info("deleting old template...")
        run_gcloud(["compute", "instance-templates", "delete", INSTANCE_TEMPLATE], check=False)
        wait_until_gone(template_exists, INSTANCE_TEMPLATE)

    with tempfile.NamedTemporaryFile(mode="w", suffix=".sh", delete=False) as f:
        f.write(STARTUP_SCRIPT)
        script_path = f.name

    logger.info("creating instance template: %s", INSTANCE_TEMPLATE)
    run_gcloud([
        "compute", "instance-templates", "create", INSTANCE_TEMPLATE,
        f"--machine-type={MACHINE_TYPE}",
        f"--image-family={IMAGE_FAMILY}",
        f"--image-project={IMAGE_PROJECT}",
        "--tags=http-server",
        f"--metadata-from-file=startup-script={script_path}",
    ])

    if mig_exists():
        logger.info("MIG exists, recreating with new template...")
        run_gcloud(["compute", "instance-groups", "managed", "delete", INSTANCE_GROUP, f"--zone={GCP_ZONE}"], check=False)
        wait_until_gone(mig_exists, INSTANCE_GROUP)

    logger.info("creating MIG: %s", INSTANCE_GROUP)
    run_gcloud([
        "compute", "instance-groups", "managed", "create", INSTANCE_GROUP,
        f"--zone={GCP_ZONE}",
        f"--template={INSTANCE_TEMPLATE}",
        f"--size={MIN_REPLICAS}",
    ])

    logger.info("setting autoscaling policy: min=%d max=%d cpu=%.0f%%", MIN_REPLICAS, MAX_REPLICAS, TARGET_CPU_UTILIZATION * 100)
    run_gcloud([
        "compute", "instance-groups", "managed", "set-autoscaling", INSTANCE_GROUP,
        f"--zone={GCP_ZONE}",
        f"--min-num-replicas={MIN_REPLICAS}",
        f"--max-num-replicas={MAX_REPLICAS}",
        f"--target-cpu-utilization={TARGET_CPU_UTILIZATION}",
        "--cool-down-period=60",
    ])

    # firewall rules — ignore errors if they already exist
    run_gcloud(["compute", "firewall-rules", "create", "allow-flask-5000",
                "--allow=tcp:5000", "--target-tags=http-server"], check=False)
    run_gcloud(["compute", "firewall-rules", "create", "allow-node-exporter-9100",
                "--allow=tcp:9100", "--target-tags=http-server"], check=False)

    logger.info("MIG '%s' ready — GCP autoscaler will manage %d-%d VMs at %d%% CPU", INSTANCE_GROUP, MIN_REPLICAS, MAX_REPLICAS, int(TARGET_CPU_UTILIZATION * 100))


def teardown_mig():
    if mig_exists():
        logger.info("deleting MIG...")
        run_gcloud(["compute", "instance-groups", "managed", "delete", INSTANCE_GROUP, f"--zone={GCP_ZONE}"], check=False)
        wait_until_gone(mig_exists, INSTANCE_GROUP)
    if template_exists():
        logger.info("deleting template...")
        run_gcloud(["compute", "instance-templates", "delete", INSTANCE_TEMPLATE], check=False)
        wait_until_gone(template_exists, INSTANCE_TEMPLATE)
    logger.info("teardown done")


def show_status():
    if not mig_exists():
        logger.warning("MIG '%s' not found. run: python3 scripts/autoscaler.py --action setup", INSTANCE_GROUP)
        return
    size = get_mig_size()
    logger.info("MIG '%s' — target size: %d VMs", INSTANCE_GROUP, size)
    run_gcloud([
        "compute", "instances", "list",
        f"--project={GCP_PROJECT}",
        "--format=table(name,zone,status,networkInterfaces[0].accessConfigs[0].natIP)",
    ], check=False)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--action", choices=["setup", "teardown", "status", "reset"], default=None)
    args = parser.parse_args()

    if args.action is None:
        if mig_exists():
            show_status()
        else:
            logger.info("MIG not found, running setup...")
            setup_mig()
            show_status()
    elif args.action == "setup":
        setup_mig()
        show_status()
    elif args.action == "teardown":
        teardown_mig()
    elif args.action == "status":
        show_status()
    elif args.action == "reset":
        logger.info("stopping autoscaler and resizing to %d VM...", MIN_REPLICAS)
        run_gcloud(["compute", "instance-groups", "managed", "stop-autoscaling", INSTANCE_GROUP, f"--zone={GCP_ZONE}"], check=False)
        run_gcloud(["compute", "instance-groups", "managed", "resize", INSTANCE_GROUP, f"--zone={GCP_ZONE}", f"--size={MIN_REPLICAS}"])
        logger.info("waiting 15s...")
        time.sleep(15)
        run_gcloud([
            "compute", "instance-groups", "managed", "set-autoscaling", INSTANCE_GROUP,
            f"--zone={GCP_ZONE}",
            f"--min-num-replicas={MIN_REPLICAS}",
            f"--max-num-replicas={MAX_REPLICAS}",
            f"--target-cpu-utilization={TARGET_CPU_UTILIZATION}",
            "--cool-down-period=60",
        ])
        logger.info("reset done, autoscaler re-enabled")
        show_status()


if __name__ == "__main__":
    main()
