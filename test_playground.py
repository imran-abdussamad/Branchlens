import json
import os
import threading
import unittest
from http.client import HTTPConnection
from unittest.mock import patch
import subprocess
import socket
import time

from render_server import PreviewHandler, PreviewServer
from playground import SLOTS, MAX_BODY, Budget, RateLimited, compiler_timeout, MAX_COMPILER_TIMEOUT


class PlaygroundTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = PreviewServer(("127.0.0.1", 0), PreviewHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def setUp(self):
        budget = patch("playground.BUDGET", Budget())
        budget.start()
        self.addCleanup(budget.stop)

    def request(self, method, path, body=None, headers=None):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=MAX_COMPILER_TIMEOUT + 10)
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

    def test_malformed_requests(self):
        headers = {"Content-Type": "application/json", "X-BranchLens-Request": "playground"}
        for body in ("{", "[" * 2000 + "]" * 2000):
            self.assertEqual(self.request("POST", "/api/playground", body, headers)[0], 400)
        self.assertEqual(self.request("POST", "/api/playground", "{}", 
                         dict(headers, **{"Transfer-Encoding": "chunked"}))[0], 400)

    def test_budget_refills(self):
        now = [0]
        budget = Budget(lambda: now[0])
        for _ in range(3):
            budget.take()
        with self.assertRaises(RateLimited):
            budget.take()
        now[0] = 5
        budget.take()
        with self.assertRaises(RateLimited):
            budget.take()

    def test_compiler_timeout_bounds(self):
        for raw, expected in (("30", 30), ("999", 45), ("0", 1), ("bad", 30)):
            with patch.dict(os.environ, {"PLAYGROUND_COMPILER_TIMEOUT": raw}):
                self.assertEqual(compiler_timeout(), expected)

    def test_timeout_releases_slot(self):
        with patch.dict(os.environ, {"PLAYGROUND_COMPILER_TIMEOUT": "30"}), \
             patch("playground.subprocess.run", side_effect=subprocess.TimeoutExpired("node", 30)) as run:
            self.assertEqual(self.analyze(dict(before="x", after="x", caller="x"))[0], 504)
        self.assertEqual(run.call_args.kwargs["timeout"], 30)
        self.assertTrue(SLOTS.acquire(blocking=False))
        SLOTS.release()

    def test_rate_limit_response(self):
        with patch("playground.BUDGET.take", side_effect=RateLimited()):
            self.assertEqual(self.analyze(dict(before="x", after="x", caller="x"))[0], 429)

    def test_worker_cap(self):
        acquired = 0
        try:
            for _ in range(8):
                self.assertTrue(self.server.slots.acquire(timeout=2))
                acquired += 1
            with socket.create_connection(self.server.server_address, timeout=2) as conn:
                conn.settimeout(2)
                self.assertEqual(conn.recv(1), b"")
        finally:
            for _ in range(acquired):
                self.server.slots.release()

    def test_request_telemetry_excludes_source(self):
        payload = dict(before="private-marker", after="x", caller="x")
        with patch("playground.analyze", return_value={"findings": []}), \
             self.assertLogs("branchlens.preview", level="INFO") as captured:
            self.assertEqual(self.analyze(payload)[0], 200)
        event = json.loads(captured.records[0].getMessage())
        self.assertEqual(set(event), {"event", "status", "elapsed_ms"})
        self.assertEqual(event["event"], "playground_request")
        self.assertEqual(event["status"], 200)
        self.assertGreaterEqual(event["elapsed_ms"], 0)
        self.assertNotIn("private-marker", captured.records[0].getMessage())

    def test_rejected_request_telemetry(self):
        with self.assertLogs("branchlens.preview", level="INFO") as captured:
            self.assertEqual(self.analyze({})[0], 400)
        self.assertEqual(json.loads(captured.records[0].getMessage())["status"], 400)

    def test_readiness_distinct_from_liveness(self):
        self.assertEqual(self.request("GET", "/health")[0], 200)
        self.assertEqual(self.request("GET", "/ready")[0], 503)
        with patch.object(self.server, "compiler_ready", True, create=True):
            self.assertEqual(self.request("GET", "/ready"), (200, b'{"ready": true}'))

    def test_invalid_compiler_output_is_backend_failure(self):
        from types import SimpleNamespace
        for raw in (b'not JSON', b'{}', b'[]'):
            with patch("playground.subprocess.run", return_value=SimpleNamespace(stdout=raw)):
                self.assertEqual(self.analyze(dict(before="x", after="x", caller="x"))[0], 502)

    def test_report_consistency(self):
        from playground import decode_report, CompilerProtocolError
        report = dict(version=2, engine="typescript-checker", decision="no_detected_breakage",
                      incomplete=False, findings=[], analysis_gaps=[], test_coverage=[], next_actions=[])
        self.assertEqual(decode_report(json.dumps(report)), report)
        for changes in (dict(incomplete=True), dict(decision="review"), dict(findings=[None])):
            with self.assertRaises(CompilerProtocolError):
                decode_report(json.dumps(dict(report, **changes)))

    def test_absolute_header_deadline(self):
        with socket.create_connection(self.server.server_address, timeout=2) as conn:
            conn.settimeout(1)
            conn.sendall(b"GET /health HTTP/1.1\r\nX-Slow: ")
            started = time.monotonic()
            closed = False
            while time.monotonic() - started < 7:
                try:
                    conn.sendall(b"x")
                    if conn.recv(1) == b"":
                        closed = True
                        break
                except socket.timeout:
                    continue
                except (BrokenPipeError, ConnectionResetError):
                    closed = True
                    break
            self.assertTrue(closed, "Slow header connection remained open")

    def test_compiler_permission_flags(self):
        with patch("playground.subprocess.run", side_effect=subprocess.CalledProcessError(1, "node")) as run:
            self.assertEqual(self.analyze(dict(before="x", after="x", caller="x"))[0], 503)
        args = run.call_args.args[0]
        self.assertIn("--permission", args)
        self.assertTrue(any(a.startswith("--allow-fs-read=") for a in args))
        self.assertFalse(any(a.startswith("--allow-fs-write") or a.startswith("--allow-child-process") for a in args))

    def test_node_permission_denies_external_fixture(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory) / "outside.txt"
            fixture.write_text("synthetic fixture")
            result = subprocess.run(
                ["node", "--permission", "--allow-fs-read=" + str(Path(__file__).resolve().parent),
                 "-e", "try { require('fs').readFileSync(process.argv[1]); process.exitCode=2; } catch(e) { if(e.code !== 'ERR_ACCESS_DENIED') process.exitCode=3; }",
                 str(fixture)], capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_os_limits_are_applied(self):
        import sys
        from pathlib import Path
        result = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("compiler_limits.py")),
             sys.executable, "-c",
             "import resource,json; print(json.dumps([resource.getrlimit(k)[0] for k in (resource.RLIMIT_CORE,resource.RLIMIT_FSIZE,resource.RLIMIT_NOFILE,resource.RLIMIT_CPU)]))"],
            capture_output=True, timeout=10, check=True)
        self.assertEqual(json.loads(result.stdout), [0, 0, 64, 30])
