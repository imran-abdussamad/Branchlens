"""Render entry point. Serve sample reports until the GitHub App is configured."""
import os
import sys
import tempfile
from pathlib import Path
from http.server import ThreadingHTTPServer

import server
from demo import seed


class PreviewHandler(server.Handler):
    def do_POST(self):
        self.reply(403, b"Sample reports are read-only.")

    def reply(self, status, body=b"", mime="text/plain", headers=()):
        if mime.startswith("text/html"):
            body = body.replace(b"<main", b"<p style='text-align:center'>Read-only preview with sample pull requests</p><main", 1)
            body = body.replace(b"await action('opened')", b"")
        super().reply(status, body, mime, headers)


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
