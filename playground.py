"""Analyse two virtual TypeScript snapshots without executing submitted code."""
import json
import logging
from pathlib import Path
import subprocess
import threading
import os
import time
import sys

LOGGER = logging.getLogger(__name__)
DEFAULT_COMPILER_TIMEOUT = 30
MAX_COMPILER_TIMEOUT = 45


def compiler_timeout():
    """Read a bounded wall-clock budget from the trusted server environment."""
    try:
        value = int(os.environ.get("PLAYGROUND_COMPILER_TIMEOUT", DEFAULT_COMPILER_TIMEOUT))
    except ValueError:
        return DEFAULT_COMPILER_TIMEOUT
    return max(1, min(MAX_COMPILER_TIMEOUT, value))


MAX_BODY = 24000
MAX_SOURCE = 6000
SLOTS = threading.BoundedSemaphore(1)


class CompilerProtocolError(Exception):
    """Compiler returned an invalid or unsupported report."""


def decode_report(raw):
    try:
        report = json.loads(raw)
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise CompilerProtocolError('Invalid compiler response') from exc
    if (not isinstance(report, dict) or report.get('version') != 2
            or report.get('engine') != 'typescript-checker'
            or report.get('decision') not in ('review', 'incomplete', 'no_detected_breakage')
            or not isinstance(report.get('incomplete'), bool)
            or any(not isinstance(report.get(key), list) for key in
                   ('findings', 'analysis_gaps', 'test_coverage', 'next_actions'))
            or any(not isinstance(item, dict) for item in report['findings'])
            or report['incomplete'] != bool(report['analysis_gaps'])
            or report['decision'] != ('review' if report['findings'] else
                                      'incomplete' if report['incomplete'] else 'no_detected_breakage')):
        raise CompilerProtocolError('Invalid compiler report schema')
    return report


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
        started = time.monotonic()
        timeout = compiler_timeout()
        try:
            result = subprocess.run(
                [sys.executable, str(Path(__file__).with_name("compiler_limits.py")),
                 "node", "--permission",
                 "--allow-fs-read=" + str(Path(__file__).resolve().parent),
                 "--max-old-space-size=192",
                 str(Path(__file__).with_name("symbol_core.cjs"))],
                input=json.dumps(data).encode(), stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, timeout=timeout, check=True,
                env={"PATH": os.environ.get("PATH", os.defpath)},
                cwd=Path(__file__).resolve().parent)
        except subprocess.TimeoutExpired:
            LOGGER.warning("Playground compiler timeout after %.2fs (budget=%ss)",
                           time.monotonic() - started, timeout)
            raise
        LOGGER.info("Playground compiler completed in %.2fs", time.monotonic() - started)
        return decode_report(result.stdout)
    finally:
        SLOTS.release()
