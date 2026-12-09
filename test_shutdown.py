import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.request import urlopen
from urllib.error import HTTPError
import server


@unittest.skipUnless(os.name == 'posix', 'POSIX signal integration')
class ShutdownTests(unittest.TestCase):
    def test_sigterm_stops_http_and_drains_worker(self):
        # Run an actual HTTP server and worker thread in an independent process.
        script = """
import threading
from http.server import ThreadingHTTPServer
import server
stop = threading.Event()
httpd = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
def work():
    stop.wait()
    print('worker drained', flush=True)
worker = threading.Thread(target=work, daemon=True)
worker.start()
print(httpd.server_port, flush=True)
server.serve_until_stopped(httpd, worker, stop, grace=3)
"""
        with tempfile.TemporaryFile() as output:
            proc = subprocess.Popen([sys.executable, '-c', script],
                                    cwd=Path(__file__).resolve().parent,
                                    stdout=output, stderr=subprocess.STDOUT)
            try:
                deadline=time.monotonic()+10
                port=None
                while time.monotonic()<deadline:
                    # Read independently of the child's shared file offset.
                    data=os.pread(output.fileno(),4096,0).decode()
                    first=data.splitlines()[:1]
                    if first and first[0].isdigit():
                        port=int(first[0])
                        try:
                            with urlopen(f'http://127.0.0.1:{port}/healthz',timeout=1) as response:
                                if response.status==200:
                                    break
                        except OSError:
                            pass
                    if proc.poll() is not None:
                        self.fail(data)
                    time.sleep(0.05)
                else:
                    self.fail('HTTP server failed to start')
                proc.send_signal(signal.SIGTERM)
                self.assertEqual(proc.wait(timeout=8),0)
                self.assertIn('worker drained',os.pread(output.fileno(),4096,0).decode())
            finally:
                if proc.poll() is None:
                    proc.kill()
                proc.wait()
