import http.client
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from http.server import ThreadingHTTPServer

import server


class HTTPSecurity(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        root = Path(self.directory.name)
        server.init(root)
        self.settings = patch.multiple(server, ROOT=root, DEMO=True)
        self.settings.start()
        self.addCleanup(self.settings.stop)
        self.http = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)

    def post(self, headers, body=b'{}'):
        conn = http.client.HTTPConnection('127.0.0.1', self.http.server_port, timeout=3)
        try:
            conn.putrequest('POST', '/api/config')
            for name, value in headers:
                conn.putheader(name, value)
            conn.endheaders(body)
            response = conn.getresponse()
            return response.status
        finally:
            conn.close()

    def test_duplicate_content_length(self):
        self.assertEqual(self.post([('Content-Length', '2'), ('Content-Length', '2')]), 400)

    def test_transfer_encoding(self):
        self.assertEqual(self.post([('Content-Length', '2'), ('Transfer-Encoding', 'chunked')]), 400)

    def test_api_body_limit(self):
        self.assertEqual(self.post([('Content-Length', '65537')]), 413)

    def test_wrong_media_type(self):
        self.assertEqual(self.post([('Content-Length', '2'), ('Content-Type', 'text/plain')]), 415)


if __name__ == '__main__':
    unittest.main()
