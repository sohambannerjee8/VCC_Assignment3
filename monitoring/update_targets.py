#!/usr/bin/env python3
# pulls running GCP VM IPs and writes them to gcp_node_targets.json
# prometheus uses file_sd to pick up changes without restarting

import argparse
import json
import logging
import subprocess
import time
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("target-updater")

TARGETS_FILE = Path(__file__).parent / "gcp_node_targets.json"
GCP_PROJECT = "assignment-3-489717"


def fetch_ips(project):
    try:
        result = subprocess.run(
            [
                "gcloud", "compute", "instances", "list",
                f"--project={project}",
                "--filter=tags.items=http-server AND status=RUNNING",
                "--format=value(networkInterfaces[0].accessConfigs[0].natIP)",
            ],
            capture_output=True, text=True, timeout=15,
        )
        if result.returncode != 0:
            logger.warning("gcloud error: %s", result.stderr.strip())
            return []
        return [ip.strip() for ip in result.stdout.strip().splitlines() if ip.strip()]
    except subprocess.TimeoutExpired:
        logger.warning("gcloud timed out")
        return []
    except FileNotFoundError:
        logger.error("gcloud not found")
        return []


def write_targets(ips):
    targets = [
        {
            "targets": [f"{ip}:9100" for ip in ips],
            "labels": {"job": "gcp-vms", "environment": "gcp", "instance": f"gcp-vm-{i+1}"},
        }
        for i, ip in enumerate(ips)
    ]
    TARGETS_FILE.write_text(json.dumps(targets, indent=2))
    if ips:
        logger.info("updated targets: %d VM(s) — %s", len(ips), ", ".join(ips))
    else:
        logger.info("no running VMs — targets cleared")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", default=GCP_PROJECT)
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--interval", type=int, default=30)
    args = parser.parse_args()

    if args.watch:
        logger.info("watching GCP VMs every %ds", args.interval)
        last = []
        while True:
            ips = fetch_ips(args.project)
            if ips != last:
                write_targets(ips)
                last = ips
            time.sleep(args.interval)
    else:
        ips = fetch_ips(args.project)
        write_targets(ips)
        print("GCP VMs:", ", ".join(ips) if ips else "none found")


if __name__ == "__main__":
    main()
