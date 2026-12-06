import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from wsgiref.util import setup_testing_defaults

import playground
import preview_wsgi
import server
from demo import seed


class PreviewWSGITests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        for target, value in (("server.ROOT", Path(directory.name)), ("server.DEMO", True),
                              ("playground.BUDGET", playground.Budget())):
            p = patch(target, value)
            p.start()
            self.addCleanup(p.stop)
        server.init(server.ROOT)
        seed(server.ROOT)

    def request(self, path, method="GET", payload=None, header=True):
        env = {}
        setup_testing_defaults(env)
        raw = json.dumps(payload).encode() if payload is not None else b""
        env.update(PATH_INFO=path, REQUEST_METHOD=method, CONTENT_LENGTH=str(len(raw)),
                   CONTENT_TYPE="application/json")
        env["wsgi.input"] = io.BytesIO(raw)
        if header:
            env["HTTP_X_BRANCHLENS_REQUEST"] = "playground"
        response = []
        body = b"".join(preview_wsgi.application(env, lambda status, headers: response.append((status, headers))))
        return int(response[0][0].split()[0]), body

    def test_read_only_routes(self):
        for path in ("/", "/playground", "/health", "/ready", "/api/home", "/report/1"):
            self.assertEqual(self.request(path)[0], 200, path)
        self.assertEqual(self.request("/api/config", "POST", {})[0], 403)
        self.assertEqual(self.request("/webhook", "POST", {})[0], 403)
        self.assertEqual(self.request("/api/playground", "POST", {}, False)[0], 403)
        self.assertEqual(self.request("/api/playground", "POST", {})[0], 400)

    def test_real_compiler(self):
        status, body = self.request("/api/playground", "POST", dict(
            before="export function f(x: number) { return x; }",
            after="export function f(x: number, y: number) { return x+y; }",
            caller="import { f } from './api';\nf(1);"))
        self.assertEqual(status, 200, body)
        report = json.loads(body)
        self.assertFalse(report["incomplete"])
        self.assertEqual([f["code"] for f in report["findings"]], [2554])
