# -*- mode: ruby -*-
# vi: set ft=ruby :
#
# Vagrantfile — provisions a local Ubuntu VM with the sample app,
# monitoring tools (Prometheus + Node Exporter + Grafana), and the
# custom Python resource monitor.

Vagrant.configure("2") do |config|
  config.vm.box = "ubuntu/jammy64"
  config.vm.hostname = "vcc-local-vm"

  # Network: host ports offset to avoid collisions (macOS AirPlay uses 5000)
  config.vm.network "forwarded_port", guest: 5000,  host: 5050   # Flask app
  config.vm.network "forwarded_port", guest: 9090,  host: 9090   # Prometheus
  config.vm.network "forwarded_port", guest: 3000,  host: 3030   # Grafana
  config.vm.network "forwarded_port", guest: 9100,  host: 9100   # Node Exporter
  config.vm.network "private_network", ip: "192.168.56.10"

  # Resources
  config.vm.provider "virtualbox" do |vb|
    vb.name   = "VCC-Local-VM"
    vb.memory = "2048"
    vb.cpus   = 2
  end

  # Sync project directory into the VM
  config.vm.synced_folder ".", "/vagrant", type: "virtualbox"

  # Provisioning script
  config.vm.provision "shell", inline: <<-SHELL
    set -e
    export DEBIAN_FRONTEND=noninteractive

    echo ">>> Updating packages"
    apt-get update -y && apt-get upgrade -y

    echo ">>> Installing Python 3, pip, venv, and utilities"
    apt-get install -y python3 python3-pip python3-venv curl wget git stress

    # ---- Sample Flask App ----
    echo ">>> Setting up sample Flask application"
    cd /vagrant/sample_app
    python3 -m venv /opt/app-venv
    /opt/app-venv/bin/pip install --upgrade pip
    /opt/app-venv/bin/pip install -r requirements.txt

    cat > /etc/systemd/system/flask-app.service <<EOF
[Unit]
Description=VCC Sample Flask App
After=network.target

[Service]
User=vagrant
WorkingDirectory=/vagrant/sample_app
ExecStart=/opt/app-venv/bin/gunicorn -w 4 -b 0.0.0.0:5000 app:app
Restart=always

[Install]
WantedBy=multi-user.target
EOF
    systemctl daemon-reload
    systemctl enable flask-app
    systemctl start flask-app

    # ---- Node Exporter (system metrics for Prometheus) ----
    echo ">>> Installing Node Exporter"
    NODE_EXPORTER_VERSION="1.7.0"
    wget -q "https://github.com/prometheus/node_exporter/releases/download/v${NODE_EXPORTER_VERSION}/node_exporter-${NODE_EXPORTER_VERSION}.linux-amd64.tar.gz" -O /tmp/node_exporter.tar.gz
    tar xzf /tmp/node_exporter.tar.gz -C /opt/
    mv /opt/node_exporter-${NODE_EXPORTER_VERSION}.linux-amd64 /opt/node_exporter

    cat > /etc/systemd/system/node-exporter.service <<EOF
[Unit]
Description=Prometheus Node Exporter
After=network.target

[Service]
ExecStart=/opt/node_exporter/node_exporter
Restart=always

[Install]
WantedBy=multi-user.target
EOF
    systemctl daemon-reload
    systemctl enable node-exporter
    systemctl start node-exporter

    # ---- Prometheus ----
    echo ">>> Installing Prometheus"
    PROMETHEUS_VERSION="2.50.1"
    wget -q "https://github.com/prometheus/prometheus/releases/download/v${PROMETHEUS_VERSION}/prometheus-${PROMETHEUS_VERSION}.linux-amd64.tar.gz" -O /tmp/prometheus.tar.gz
    tar xzf /tmp/prometheus.tar.gz -C /opt/
    mv /opt/prometheus-${PROMETHEUS_VERSION}.linux-amd64 /opt/prometheus
    cp /vagrant/monitoring/prometheus.yml /opt/prometheus/prometheus.yml
    cp /vagrant/monitoring/alert_rules.yml /opt/prometheus/alert_rules.yml

    cat > /etc/systemd/system/prometheus.service <<EOF
[Unit]
Description=Prometheus Monitoring
After=network.target

[Service]
ExecStart=/opt/prometheus/prometheus --config.file=/opt/prometheus/prometheus.yml --storage.tsdb.path=/opt/prometheus/data
Restart=always

[Install]
WantedBy=multi-user.target
EOF
    systemctl daemon-reload
    systemctl enable prometheus
    systemctl start prometheus

    # ---- Grafana ----
    echo ">>> Installing Grafana"
    apt-get install -y adduser libfontconfig1 musl
    wget -q "https://dl.grafana.com/oss/release/grafana_10.3.1_amd64.deb" -O /tmp/grafana.deb
    dpkg -i /tmp/grafana.deb
    systemctl daemon-reload
    systemctl enable grafana-server
    systemctl start grafana-server

    # ---- Python Monitor dependencies ----
    echo ">>> Installing monitor dependencies"
    /opt/app-venv/bin/pip install psutil requests

    # ---- Google Cloud SDK ----
    echo ">>> Installing Google Cloud SDK"
    echo "deb [signed-by=/usr/share/keyrings/cloud.google.gpg] https://packages.cloud.google.com/apt cloud-sdk main" \
      | tee /etc/apt/sources.list.d/google-cloud-sdk.list
    curl -fsSL https://packages.cloud.google.com/apt/doc/apt-key.gpg \
      | gpg --dearmor -o /usr/share/keyrings/cloud.google.gpg
    apt-get update -y && apt-get install -y google-cloud-cli

    echo ""
    echo "============================================"
    echo "  Provisioning complete!"
    echo "  Flask App   : http://localhost:5050  (host) / :5000 (guest)"
    echo "  Prometheus  : http://localhost:9090"
    echo "  Grafana     : http://localhost:3030  (host) / :3000 (guest)"
    echo "  Node Export : http://localhost:9100/metrics"
    echo "============================================"
  SHELL
end
