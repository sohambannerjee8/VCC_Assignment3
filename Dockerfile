FROM ubuntu:22.04

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update -y && apt-get install -y \
    python3 python3-pip python3-venv \
    curl wget git stress procps net-tools \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY sample_app/requirements.txt /app/sample_app/requirements.txt
RUN python3 -m venv /opt/app-venv \
    && /opt/app-venv/bin/pip install --upgrade pip \
    && /opt/app-venv/bin/pip install -r /app/sample_app/requirements.txt \
    && /opt/app-venv/bin/pip install psutil requests

COPY sample_app/ /app/sample_app/
COPY monitoring/ /app/monitoring/
COPY scripts/   /app/scripts/

EXPOSE 5000

CMD ["/opt/app-venv/bin/gunicorn", "-w", "4", "-b", "0.0.0.0:5000", "--chdir", "/app/sample_app", "app:app"]
