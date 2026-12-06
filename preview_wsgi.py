"""Read-only preview WSGI adapter. No GitHub App credentials or write routes."""
import json
import logging
import os
import subprocess
import tempfile
import time
from pathlib import Path
from http import HTTPStatus

import playground
import server
from demo import seed

ROOT = Path(__file__).resolve().parent
LOG = logging.getLogger("branchlens.preview")


class SampleRequest:
    command = "GET"
    headers = {}

    def __init__(self, path):
        self.path = path

    def reply(self, status, body=b"", mime="text/plain", headers=()):
        self.response = (status, body, mime, headers)


def application(environ, start_response):
    path = environ.get("PATH_INFO", "")
    method = environ.get("REQUEST_METHOD", "")
    started = time.monotonic()
    status = 500

    def respond(code, body=b"", mime="text/plain", headers=()):
        nonlocal status
        status = code
        start_response(f"{code} {HTTPStatus(code).phrase}", [
            ("Content-Type", mime), ("Content-Length", str(len(body))),
            ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
            ("X-Frame-Options", "DENY"), ("Referrer-Policy", "no-referrer"),
            ("X-BranchLens-Preview", "read-only"), *headers])
        return [body]

    try:
        if method == "GET":
            if path in ("/health", "/ready"):
                return respond(200, b'{"ready":true}' if path == "/ready" else b'{"status":"ok","mode":"preview"}', "application/json")
            if path == "/playground":
                return respond(200, (ROOT / "playground.html").read_bytes(), "text/html; charset=utf-8")
            if path == "/" or path.startswith("/report/") or path == "/api/home" or path.startswith("/api/report/"):
                req = SampleRequest(path)
                try:
                    with server.connect(server.ROOT) as db:
                        server.Handler.route(req, db)
                    return respond(*req.response)
                except (ValueError, KeyError, TypeError, PermissionError):
                    return respond(404)
            return respond(404)
        if method != "POST" or path != "/api/playground":
            return respond(403)
        if environ.get("HTTP_X_BRANCHLENS_REQUEST") != "playground":
            return respond(403)
        if environ.get("CONTENT_TYPE", "").split(";")[0].strip().lower() != "application/json":
            return respond(415)
        try:
            size = int(environ.get("CONTENT_LENGTH") or "0")
            if not 0 < size <= playground.MAX_BODY:
                return respond(413)
            raw = environ["wsgi.input"].read(size)
            if len(raw) != size:
                return respond(400)
            report = playground.analyze(json.loads(raw))
            return respond(200, json.dumps(report).encode(), "application/json")
        except (ValueError, UnicodeError, RecursionError):
            return respond(400)
        except (playground.RateLimited, BlockingIOError):
            return respond(429, headers=[("Retry-After", "5")])
        except subprocess.TimeoutExpired:
            return respond(504)
        except playground.CompilerProtocolError:
            return respond(502)
        except (OSError, subprocess.CalledProcessError):
            return respond(503)
    finally:
        if method == "POST" and path == "/api/playground":
            LOG.info(json.dumps(dict(event="playground_request", status=status,
                                     elapsed_ms=round((time.monotonic()-started)*1000))))


def main():
    from waitress import serve
    if os.environ.get("GITHUB_APP_ID"):
        raise RuntimeError("Preview must not run with GitHub App credentials")
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    with tempfile.TemporaryDirectory() as directory:
        server.ROOT = Path(directory)
        server.DEMO = True
        server.init(server.ROOT)
        seed(server.ROOT)
        report = playground.analyze(dict(
            before="export function f(x: number) { return x; }",
            after="export function f(x: number, y: number) { return x+y; }",
            caller="import { f } from './api';\nf(1);"))
        if report["incomplete"] or [f["code"] for f in report["findings"]] != [2554]:
            raise RuntimeError("Compiler startup verification failed")
        playground.BUDGET = playground.Budget()
        serve(application, host="0.0.0.0", port=int(os.environ.get("PORT", "10000")),
              threads=4, connection_limit=16, channel_timeout=5, cleanup_interval=1,
              max_request_header_size=8192, max_request_body_size=playground.MAX_BODY,
              clear_untrusted_proxy_headers=True)


if __name__ == "__main__":
    main()
