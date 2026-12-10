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

    def end_headers(self):
        self.send_header("X-BranchLens-Preview", "read-only")
        super().end_headers()


if __name__ == "__main__":
    port = os.environ.get("PORT", "10000")
    if os.environ.get("GITHUB_APP_ID"):
        if not os.environ.get("PUBLIC_URL") and os.environ.get("RENDER_EXTERNAL_URL"):
            os.environ["PUBLIC_URL"] = os.environ["RENDER_EXTERNAL_URL"]
        os.environ["BIND_ADDRESS"] = "0.0.0.0"
        os.execv(sys.executable, [sys.executable, "server.py", "--port", port])

    with tempfile.TemporaryDirectory() as directory:
        server.ROOT = Path(directory)
        server.DEMO = True
        server.init(server.ROOT)
        seed(server.ROOT)
        server.serve_until_stopped(ThreadingHTTPServer(("0.0.0.0", int(port)), PreviewHandler))
