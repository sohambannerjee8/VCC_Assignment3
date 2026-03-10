import os
import math
import threading
from flask import Flask, jsonify, request
from prometheus_flask_exporter import PrometheusMetrics

app = Flask(__name__)
metrics = PrometheusMetrics(app)

stressed = False
stress_threads = []


def burn_cpu():
    while stressed:
        math.factorial(50000)


@app.get("/")
def index():
    return jsonify(service="vcc-sample-app", status="running", host=os.uname().nodename)


@app.get("/health")
def health():
    return jsonify(status="healthy")


@app.post("/stress/start")
def stress_start():
    global stressed, stress_threads
    if stressed:
        return jsonify(status="already running"), 409

    n = int(request.args.get("threads") or request.args.get("thread") or 8)
    stressed = True
    stress_threads = [threading.Thread(target=burn_cpu, daemon=True) for _ in range(n)]
    for t in stress_threads:
        t.start()
    return jsonify(status="stress started", threads=n)


@app.post("/stress/stop")
def stress_stop():
    global stressed, stress_threads
    stressed = False
    for t in stress_threads:
        t.join(timeout=5)
    stress_threads = []
    return jsonify(status="stress stopped")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
