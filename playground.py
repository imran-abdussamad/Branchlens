"""Analyse two virtual TypeScript snapshots without executing submitted code."""
import json
from pathlib import Path
import subprocess
import threading

MAX_BODY = 24000
MAX_SOURCE = 6000
SLOTS = threading.BoundedSemaphore(1)


def analyze(payload):
    if not isinstance(payload, dict) or set(payload) != {"before", "after", "caller"}:
        raise ValueError("Expected before, after and caller source.")
    if any(not isinstance(v, str) or not v.strip() or len(v.encode("utf-8")) > MAX_SOURCE
           for v in payload.values()):
        raise ValueError("Each source must contain 1–6000 UTF-8 bytes.")
    if not SLOTS.acquire(blocking=False):
        raise BlockingIOError("Compiler busy. Try again shortly.")
    try:
        data = dict(base={"api.ts": payload["before"], "caller.ts": payload["caller"]},
                    head={"api.ts": payload["after"], "caller.ts": payload["caller"]},
                    base_sha="playground-base", head_sha="playground-head",
                    changed=["api.ts"], gaps=[], dependencies={})
        result = subprocess.run(
            ["node", "--max-old-space-size=192",
             str(Path(__file__).with_name("symbol_core.cjs"))],
            input=json.dumps(data).encode(), stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=15, check=True)
        return json.loads(result.stdout)
    finally:
        SLOTS.release()
