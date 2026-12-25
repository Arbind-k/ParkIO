"""Measure first process readiness and exercise the documented command over HTTP."""

import json
import os
import signal
import subprocess
import sys
import time
from http.client import HTTPConnection
from pathlib import Path

import psutil

out = Path(sys.argv[1])
port = int(os.environ.get("PARKIO_TEST_PORT", 8000))
t = time.perf_counter()
args = [sys.executable, "-m", "backend"]
if port != 8000:
    args += ["--port", str(port)]
proc = subprocess.Popen(args, stdout=subprocess.PIPE, text=True)
try:
    line = proc.stdout.readline()
    if "ParkIO is ready" not in line:
        raise RuntimeError("Could not start local server")
    port = int(line.split("127.0.0.1:")[1].split()[0])
    result = {
        "start_seconds": time.perf_counter() - t,
        "rss_bytes": psutil.Process(proc.pid).memory_info().rss,
    }
    for path, body in [
        ("health", None),
        (
            "search",
            '{"address":"Rogers Arena","arrival":"2026-12-22T10:00","duration_minutes":120,"limit":1}',
        ),
        ("suggest?q=605%20Expo", None),
    ]:
        c = HTTPConnection("127.0.0.1", port, timeout=15)
        c.request(
            "POST" if body else "GET",
            "/api/" + path,
            body,
            {"Content-Type": "application/json"},
        )
        response = c.getresponse()
        assert response.status == 200
        result[path] = json.loads(response.read())
        c.close()
    (out / "first_run.json").write_text(json.dumps(result, indent=2))
finally:
    proc.send_signal(signal.SIGINT)
    proc.wait(10)
