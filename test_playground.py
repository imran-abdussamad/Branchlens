import json
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer

from render_server import PreviewHandler
from playground import SLOTS, MAX_BODY


class PlaygroundTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), PreviewHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def request(self, method, path, body=None, headers=None):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=25)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            response = conn.getresponse()
            return response.status, response.read()
        finally:
            conn.close()

    def analyze(self, payload):
        return self.request("POST", "/api/playground", json.dumps(payload),
                            {"Content-Type": "application/json",
                             "X-BranchLens-Request": "playground"})

    def test_real_compiler(self):
        payload = dict(before="export function f(x: number) { return x; }",
                       after="export function f(x: number, y: string) { return x; }",
                       caller="import { f } from './api';\nf(10);")
        status, body = self.analyze(payload)
        self.assertEqual(status, 200, body)
        report = json.loads(body)
        self.assertEqual(report["decision"], "review")
        self.assertEqual([(f["path"], f["line"], f["code"]) for f in report["findings"]],
                         [("caller.ts", 2, 2554)])
        payload["after"] = payload["before"]
        status, body = self.analyze(payload)
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["findings"], [])

    def test_routes_and_validation(self):
        self.assertEqual(self.request("GET", "/health")[0], 200)
        self.assertIn(b"Run analysis", self.request("GET", "/playground")[1])
        self.assertEqual(self.request("POST", "/api/config", "{}")[0], 403)
        self.assertEqual(self.request("POST", "/api/playground", "{}")[0], 403)
        self.assertEqual(self.analyze({})[0], 400)
        self.assertEqual(self.analyze(dict(before="x"*MAX_BODY, after="x", caller="x"))[0], 413)

    def test_busy(self):
        self.assertTrue(SLOTS.acquire(blocking=False))
        try:
            self.assertEqual(self.analyze(dict(before="x", after="x", caller="x"))[0], 429)
        finally:
            SLOTS.release()
