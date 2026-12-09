import json
import tempfile
import threading
import unittest
from pathlib import Path
from http.server import ThreadingHTTPServer
from urllib.request import urlopen
from urllib.error import HTTPError
from unittest.mock import patch, Mock
import server


class HealthTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        server.init(self.root)
        settings = patch.multiple(server, ROOT=self.root, DEMO=False, WORKER=None)
        settings.start()
        self.addCleanup(settings.stop)
        svc = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        threading.Thread(target=svc.serve_forever, daemon=True).start()
        self.addCleanup(svc.server_close)
        self.addCleanup(svc.shutdown)
        self.url = f'http://127.0.0.1:{svc.server_port}'

    def read(self, path):
        try:
            with urlopen(self.url + path, timeout=3) as res:
                return res.status, json.load(res)
        except HTTPError as exc:
            with exc:
                return exc.code, json.load(exc)

    def test_liveness_independent_of_worker(self):
        self.assertEqual(self.read('/healthz'), (200, {'status':'ok','mode':'live'}))

    def test_readiness_requires_worker(self):
        self.assertEqual(self.read('/readyz')[0], 503)
        with patch.object(server, 'WORKER', Mock(is_alive=Mock(return_value=True))):
            self.assertEqual(self.read('/readyz')[0], 200)

    def test_preview_readiness_requires_database(self):
        with patch.object(server, 'DEMO', True):
            self.assertEqual(self.read('/readyz'), (200, {'status':'ok','mode':'preview'}))
            with patch.object(server, 'ROOT', self.root / 'missing'):
                self.assertEqual(self.read('/readyz')[0], 503)
