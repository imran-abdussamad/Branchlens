"""Render entry point. Serve sample reports until the GitHub App is configured."""
import json
import subprocess
from urllib.parse import urlparse
import playground
import os
import sys
import tempfile
from pathlib import Path
from http.server import ThreadingHTTPServer

import server
from demo import seed


class PreviewHandler(server.Handler):
    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/playground":
            return self.reply(200, Path(__file__).with_name("playground.html").read_bytes(),
                              "text/html; charset=utf-8")
        if path == "/health":
            return self.reply(200, b'{"status":"ok","mode":"preview"}', "application/json")
        super().do_GET()

    def do_POST(self):
        if self.path != "/api/playground":
            return self.reply(403, b"Sample reports are read-only.")
        if self.headers.get("X-BranchLens-Request") != "playground":
            return self.reply(403, b"Invalid request header.")
        if self.headers.get_content_type() != "application/json":
            return self.reply(415, b"Expected JSON.")
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= playground.MAX_BODY:
                return self.reply(413, b"Invalid request size.")
            self.connection.settimeout(5)
            payload = json.loads(self.rfile.read(size))
            result = playground.analyze(payload)
        except (ValueError, UnicodeError):
            return self.reply(400, b"Invalid source or JSON.")
        except BlockingIOError:
            return self.reply(429, b"Compiler busy. Try again shortly.")
        except TimeoutError:
            return self.reply(408, b"Request timed out.")
        except subprocess.TimeoutExpired:
            return self.reply(504, b"Compiler timed out.")
        except (OSError, subprocess.CalledProcessError):
            return self.reply(503, b"Compiler unavailable.")
        return self.reply(200, json.dumps(result).encode(), "application/json")

    def end_headers(self):
        self.send_header("X-BranchLens-Preview", "read-only")
        super().end_headers()


if __name__ == "__main__":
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
        ThreadingHTTPServer(("0.0.0.0", int(port)), PreviewHandler).serve_forever()
