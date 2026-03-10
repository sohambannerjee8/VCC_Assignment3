#!/usr/bin/env python3
"""
Generate the architecture diagram for the VCC auto-scaling project.

Dependencies:
    pip install diagrams

Requires Graphviz system package:
    brew install graphviz        # macOS
    sudo apt install graphviz    # Ubuntu/Debian

Usage:
    python diagrams/architecture.py
    # Produces: vcc_autoscale_architecture.png
"""

from diagrams import Cluster, Diagram, Edge
from diagrams.onprem.compute import Server
from diagrams.onprem.monitoring import Grafana, Prometheus
from diagrams.onprem.network import Gunicorn
from diagrams.programming.language import Python
from diagrams.gcp.compute import GCE, ComputeEngine
from diagrams.gcp.network import FirewallRules
from diagrams.generic.device import Tablet


with Diagram(
    "VCC — Local VM Monitoring & Auto-Scaling to GCP",
    filename="vcc_autoscale_architecture",
    show=False,
    direction="TB",
    outformat="png",
    graph_attr={"fontsize": "14", "pad": "0.5"},
):

    user = Tablet("User / Browser\n(stress test curl)")

    with Cluster("Host Machine (macOS Apple Silicon)\nLocal Monitoring Stack"):
        with Cluster("Docker Compose — 4 Containers"):
            node_exp  = Server("Node Exporter\n:9100\n(local host metrics)")
            prom      = Prometheus("Prometheus\n:9090\nfile_sd_configs")
            grafana   = Grafana("Grafana\n:3030\n(dashboard)")

        monitor        = Python("monitor.py\n(watches GCP only\nno local CPU check)")
        target_updater = Python("update_targets.py\n(polls gcloud every 20s\nwrites gcp_node_targets.json)")

        node_exp >> Edge(label="scrape :9100") >> prom
        prom     >> Edge(label="data source")  >> grafana
        target_updater >> Edge(
            label="updates targets file",
            color="orange",
            style="dashed",
        ) >> prom

    with Cluster("Google Cloud Platform"):
        firewall = FirewallRules("Firewall\nTCP :5000 (Flask)\nTCP :9100 (Node Exporter)")

        with Cluster("Managed Instance Group  vcc-app-mig\nGCP Autoscaler: min=1, max=5, target CPU=75%"):
            mig   = ComputeEngine("GCP Autoscaler\n(scales on GCP VM CPU > 75%)")
            gce_1 = GCE("VM 1\nFlask+Gunicorn\nNode Exporter")
            gce_2 = GCE("VM 2\nFlask+Gunicorn\nNode Exporter")
            gce_3 = GCE("VM N\nFlask+Gunicorn\nNode Exporter")
            mig >> [gce_1, gce_2, gce_3]

    # User sends stress directly to GCP VM
    user >> Edge(
        label="POST /stress/start?threads=50\n(to GCP VM IP:5000)",
        color="red",
        style="bold",
    ) >> firewall
    firewall >> gce_1

    # Prometheus scrapes GCP VMs dynamically
    prom >> Edge(
        label="scrape :9100/metrics\n(dynamic IPs via gcp_node_targets.json)",
        color="blue",
        style="dashed",
    ) >> gce_1

    # update_targets.py fetches IPs from gcloud
    target_updater >> Edge(
        label="gcloud instances list",
        color="orange",
        style="dashed",
    ) >> mig

    # monitor.py watches GCP VM count (read-only)
    monitor >> Edge(
        label="gcloud list-instances\n(read-only, logs scale events)",
        color="gray",
        style="dotted",
    ) >> mig
