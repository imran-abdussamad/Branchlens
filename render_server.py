"""Render entry point. Serve sample reports until the GitHub App is configured."""
import json
import logging
import subprocess
from urllib.parse import urlparse
import playground
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from http.server import ThreadingHTTPServer

import server
from demo import seed


class PreviewServer(ThreadingHTTPServer):
    """Bound worker threads, including clients still sending headers."""
    daemon_threads = True

    def __init__(self, address, handler):
        self.slots = threading.BoundedSemaphore(8)
        super().__init__(address, handler)

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()


class PreviewHandler(server.Handler):
    # One request per connection; do not retain idle keep-alive workers.
    protocol_version = 'HTTP/1.0'

    def handle_one_request(self):
        # Absolute header deadline, including slow trickle clients.
        lock = threading.Lock()
        active = True
        def expire():
            with lock:
                if active:
                    try:
                        self.connection.shutdown(2)
                    except OSError:
                        pass
        timer = threading.Timer(5, expire)
        timer.daemon = True
        self._header_deadline_cancel = lambda: cancel()
        def cancel():
            nonlocal active
            with lock:
                active = False
            timer.cancel()
        timer.start()
        try:
            super().handle_one_request()
        finally:
            cancel()
            self.close_connection = True

    def parse_request(self):
        try:
            return super().parse_request()
        finally:
            self._header_deadline_cancel()

    def setup(self):
        self.request.settimeout(5)
        super().setup()

    def read_body(self, size):
        deadline = time.monotonic() + 5
        chunks = bytearray()
        while len(chunks) < size:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError()
            self.connection.settimeout(remaining)
            chunk = self.rfile.read1(size - len(chunks))
            if not chunk:
                raise ValueError("Truncated request")
            chunks.extend(chunk)
        return bytes(chunks)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/playground":
            return self.reply(200, Path(__file__).with_name("playground.html").read_bytes(),
                              "text/html; charset=utf-8")
        if path == "/ready":
            ready = bool(getattr(self.server, "compiler_ready", False))
            return self.reply(200 if ready else 503,
                              json.dumps({"ready": ready}).encode(), "application/json")
        if path == "/health":
            return self.reply(200, b'{"status":"ok","mode":"preview"}', "application/json")
        super().do_GET()

    def do_POST(self):
        self.playground_started = time.monotonic() if self.path == '/api/playground' else None
        self.playground_status = None
        try:
            return self.handle_preview_post()
        finally:
            if self.playground_started is not None:
                logging.getLogger('branchlens.preview').info(json.dumps({
                    'event': 'playground_request',
                    'status': self.playground_status,
                    'elapsed_ms': round((time.monotonic() - self.playground_started) * 1000),
                }))

    def reply(self, status, body=b'', mime='text/plain', headers=()):
        self.playground_status = status
        return super().reply(status, body, mime, [*headers, ('Connection', 'close')])

    def handle_preview_post(self):
        if self.path != "/api/playground":
            return self.reply(403, b"Sample reports are read-only.")
        if self.headers.get("X-BranchLens-Request") != "playground":
            return self.reply(403, b"Invalid request header.")
        if self.headers.get_content_type() != "application/json":
            return self.reply(415, b"Expected JSON.")
        try:
            lengths = self.headers.get_all("Content-Length", [])
            if self.headers.get("Transfer-Encoding") or len(lengths) != 1:
                return self.reply(400, b"Invalid request framing.")
            size = int(lengths[0])
            if not 0 < size <= playground.MAX_BODY:
                return self.reply(413, b"Invalid request size.")
            payload = json.loads(self.read_body(size))
            self.connection.settimeout(5)
            result = playground.analyze(payload)
        except (ValueError, UnicodeError, RecursionError):
            return self.reply(400, b"Invalid source or JSON.")
        except playground.RateLimited:
            return self.reply(429, b"Rate limit reached. Try again shortly.", headers=[("Retry-After", "5")])
        except BlockingIOError:
            return self.reply(429, b"Compiler busy. Try again shortly.")
        except TimeoutError:
            return self.reply(408, b"Request timed out.")
        except subprocess.TimeoutExpired:
            return self.reply(504, b"Compiler timed out.")
        except playground.CompilerProtocolError:
            logging.getLogger('branchlens.preview').warning('Invalid compiler report')
            return self.reply(502, b'Invalid compiler response.')
        except (OSError, subprocess.CalledProcessError):
            return self.reply(503, b"Compiler unavailable.")
        return self.reply(200, json.dumps(result).encode(), "application/json")

    def end_headers(self):
        self.send_header("X-BranchLens-Preview", "read-only")
        super().end_headers()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    port = os.environ.get("PORT", "10000")
    if os.environ.get("GITHUB_APP_ID"):
        os.environ.setdefault("PUBLIC_URL", os.environ["RENDER_EXTERNAL_URL"])
        os.environ["BIND_ADDRESS"] = "0.0.0.0"
        os.execv(sys.executable, [sys.executable, "server.py", "--port", port])

    with tempfile.TemporaryDirectory() as directory:
        server.ROOT = Path(directory)
        server.DEMO = True
        server.init(server.ROOT)
        seed(server.ROOT)
        # Fail startup if the actual compiler cannot produce the expected report.
        report = playground.analyze(dict(
            before="export function f(x: number) { return x; }",
            after="export function f(x: number, y: number) { return x+y; }",
            caller="import { f } from './api';\nf(1);"))
        if report["incomplete"] or [f["code"] for f in report["findings"]] != [2554]:
            raise RuntimeError("Compiler startup verification failed")
        playground.BUDGET = playground.Budget()
        with PreviewServer(("0.0.0.0", int(port)), PreviewHandler) as httpd:
            httpd.compiler_ready = True
            httpd.serve_forever()
