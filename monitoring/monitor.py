#!/usr/bin/env python3
# watches the GCP MIG and logs when VMs are added/removed
# local machine only monitors — all scaling is handled by GCP autoscaler

import argparse
import json
import logging
import subprocess
import time
from pathlib import Path

LOG_FILE = Path(__file__).parent / "monitor.log"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(LOG_FILE),
    ],
)
logger = logging.getLogger("gcp-monitor")


def run_gcloud(args, project):
    cmd = ["gcloud"] + args + [f"--project={project}", "--quiet", "--format=json"]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=15)


def get_instances(project, zone, group):
    result = run_gcloud([
        "compute", "instance-groups", "managed", "list-instances", group,
        f"--zone={zone}",
    ], project)
    if result.returncode != 0:
        return []
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        return []


def watch(project, zone, group, interval):
    logger.info("monitoring GCP MIG=%s project=%s every %ds", group, project, interval)
    prev_count = -1

    while True:
        instances = get_instances(project, zone, group)
        count = len(instances)
        running = sum(1 for i in instances if i.get("instanceStatus") == "RUNNING")

        if count != prev_count and prev_count >= 0:
            diff = count - prev_count
            if diff > 0:
                logger.warning("GCP SCALED OUT: %d → %d VMs  (autoscaler added %d VM(s))", prev_count, count, diff)
            else:
                logger.info("GCP scaled in: %d → %d VMs  (autoscaler removed %d VM(s))", prev_count, count, abs(diff))

        prev_count = count
        logger.info("MIG '%s' — %d total / %d running VMs", group, count, running)

        # also print the VM list with IPs
        result = run_gcloud([
            "compute", "instances", "list",
            "--filter=tags.items=http-server",
            "--format=table(name,zone,status,networkInterfaces[0].accessConfigs[0].natIP)",
        ], project)
        if result.returncode == 0 and "NAME" in result.stdout:
            for line in result.stdout.strip().splitlines():
                logger.info("  %s", line)

        time.sleep(interval)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", default="assignment-3-489717")
    parser.add_argument("--zone", default="us-central1-a")
    parser.add_argument("--group", default="vcc-app-mig")
    parser.add_argument("--threshold", type=float, default=75.0)
    parser.add_argument("--interval", type=int, default=15)
    args = parser.parse_args()

    watch(args.project, args.zone, args.group, args.interval)


if __name__ == "__main__":
    main()
