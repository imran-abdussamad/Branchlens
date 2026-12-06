"""Local-only preview probe; run inside a resource-limited container."""
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
URL = "http://127.0.0.1:10000"
PAYLOAD = json.dumps({
    "before": "export function f(x: number) { return x; }",
    "after": "export function f(x: number, y: number) { return x+y; }",
    "caller": "import { f } from './api';\nf(1);"
}).encode()


def request(path, payload=None):
    headers = {"Content-Type": "application/json", "X-BranchLens-Request": "playground"}
    with urlopen(Request(URL + path, data=payload, headers=headers), timeout=50) as response:
        return json.load(response)


def main():
    env = dict(os.environ, PORT="10000")
    env.pop("GITHUB_APP_ID", None)
    entrypoint = "preview_wsgi.py" if env.get("BRANCHLENS_SMOKE_WSGI") == "1" else "render_server.py"
    server = subprocess.Popen([sys.executable, str(ROOT / entrypoint)],
                              env=env, cwd=ROOT)
    try:
        deadline = time.monotonic() + 60
        while True:
            try:
                request("/ready")
                break
            except OSError:
                if server.poll() is not None or time.monotonic() >= deadline:
                    raise
                time.sleep(.5)
        elapsed = []
        for i in range(5):
            start = time.monotonic()
            report = request("/api/playground", PAYLOAD)
            elapsed.append(round(time.monotonic() - start, 3))
            if report["decision"] != "review" or not any(
                f["code"] == 2554 and f["path"] == "caller.ts"
                for f in report["findings"]
            ):
                raise AssertionError("Expected compiler finding missing")
            if i < 4:
                time.sleep(5.1)
        peak = Path("/sys/fs/cgroup/memory.peak")
        print(json.dumps({"samples_seconds": elapsed,
                          "median_seconds": statistics.median(elapsed),
                          "max_seconds": max(elapsed),
                          "cgroup_peak_bytes": int(peak.read_text()) if peak.exists() else None,
                          "scope": "local container, not Render"}, indent=2))
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()


if __name__ == "__main__":
    main()
