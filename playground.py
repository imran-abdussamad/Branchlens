"""Analyse two virtual TypeScript snapshots without executing submitted code."""
import json
from pathlib import Path
import subprocess
import threading
import os
import time

MAX_BODY = 24000
MAX_SOURCE = 6000
SLOTS = threading.BoundedSemaphore(1)


class RateLimited(Exception):
    pass


class Budget:
    """Process-wide token bucket: burst of 3, refill one every 5 seconds."""
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.updated = clock()
        self.tokens = 3.0
        self.lock = threading.Lock()

    def take(self):
        with self.lock:
            now = self.clock()
            self.tokens = min(3.0, self.tokens + (now - self.updated) / 5)
            self.updated = now
            if self.tokens < 1:
                raise RateLimited()
            self.tokens -= 1


BUDGET = Budget()


def analyze(payload):
    if not isinstance(payload, dict) or set(payload) != {"before", "after", "caller"}:
        raise ValueError("Expected before, after and caller source.")
    if any(not isinstance(v, str) or not v.strip() or len(v.encode("utf-8")) > MAX_SOURCE
           for v in payload.values()):
        raise ValueError("Each source must contain 1–6000 UTF-8 bytes.")
    if not SLOTS.acquire(blocking=False):
        raise BlockingIOError("Compiler busy. Try again shortly.")
    try:
        BUDGET.take()
        data = dict(base={"api.ts": payload["before"], "caller.ts": payload["caller"]},
                    head={"api.ts": payload["after"], "caller.ts": payload["caller"]},
                    base_sha="playground-base", head_sha="playground-head",
                    changed=["api.ts"], gaps=[], dependencies={})
        result = subprocess.run(
            ["node", "--max-old-space-size=192",
             str(Path(__file__).with_name("symbol_core.cjs"))],
            input=json.dumps(data).encode(), stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=15, check=True,
            env={"PATH": os.environ.get("PATH", os.defpath)},
            cwd=Path(__file__).resolve().parent)
        return json.loads(result.stdout)
    finally:
        SLOTS.release()
