import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from demo import sample
import offline_job as job
from isolated_review import review, require_isolation
from store import DEFAULT


def fixture(frontend=False):
    with tempfile.TemporaryDirectory() as tmp:
        base, head = sample(Path(tmp), frontend=frontend)
        wire = subprocess.check_output(
            ['git', 'upload-pack', '--stateless-rpc', tmp],
            input=job.fetch_request(base, head), env=dict(os.environ, GIT_PROTOCOL='version=2'))
    header = dict(base=base, head=head, config=None if frontend else DEFAULT)
    return json.dumps(header).encode() + b'\n' + wire, head


class OfflineTests(unittest.TestCase):
    def test_real_git(self):
        for frontend in (False, True):
            data, head = fixture(frontend)
            report = review(io.BytesIO(data))
            self.assertEqual(report['head'], head)
            self.assertTrue(report['findings'])

    def test_malformed_and_truncated(self):
        data, _ = fixture()
        for wire in (data[:-5], data.replace(b'packfile', b'badframe'), b'{}'):
            with self.assertRaises(ValueError):
                review(io.BytesIO(wire))

    def test_reject_invalid_request_before_http(self):
        with patch('http.client.HTTPSConnection') as connection:
            with self.assertRaises(ValueError):
                job.download('org/../repo', 'a'*40, 'b'*40, 'secret')
            with self.assertRaises(ValueError):
                job.download('org/repo', '--help', 'b'*40, 'secret')
            connection.return_value.request.assert_not_called()

    def test_launcher_drift(self):
        with patch('os.geteuid', return_value=1000), patch('os.statvfs') as fs, \
             patch('socket.if_nameindex') as interfaces, patch.dict(os.environ, {}, clear=True):
            fs.return_value.f_flag = os.ST_RDONLY
            interfaces.return_value = [(1, 'lo')]
            require_isolation()
            with patch.dict(os.environ, GH_TOKEN='secret'), self.assertRaises(RuntimeError):
                require_isolation()
            interfaces.return_value.append((2, 'eth0'))
            with self.assertRaises(RuntimeError):
                require_isolation()
            interfaces.return_value = [(1, 'lo')]
            fs.return_value.f_flag = 0
            with self.assertRaises(RuntimeError):
                require_isolation()

    def test_no_fallback(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(job, 'exchange') as run:
            with self.assertRaises(KeyError):
                job.hosted_review('org/repo', 'a'*40, 'b'*40, 'secret', {})
            run.assert_not_called()

    def test_cleanup_on_failure(self):
        with patch.object(job, 'exchange', side_effect=TimeoutError) as run, \
             patch.object(subprocess, 'run') as cleanup:
            with self.assertRaises(TimeoutError):
                job.container(b'opaque', 'sha256:'+'a'*64)
            cmd, data, seconds = run.call_args.args
            self.assertEqual(data, b'opaque')
            self.assertEqual(seconds, 255)
            for flag in ('--runtime=runsc', '--network=none', '--read-only', '--rm',
                         '--cap-drop=ALL', '--pull=never', '--user=1000:1000'):
                self.assertIn(flag, cmd)
            self.assertFalse(set(cmd) & {'-v', '-e', '--env', '--mount'})
            self.assertEqual(cleanup.call_args.args[0], ['docker','rm','-f',cmd[3]])

    def test_output_and_time_bounds(self):
        with self.assertRaises(ValueError):
            job.exchange([sys.executable, '-c', 'print("x"*1000)'], b'', 5, 100)
        with self.assertRaises(TimeoutError):
            job.exchange([sys.executable, '-c', 'import time; time.sleep(10)'], b'', .1)

    def test_token_stays_in_transfer(self):
        with patch.object(job, 'exchange', return_value=b'opaque') as run:
            wire = job.payload('org/repo','a'*40,'b'*40,'secret',DEFAULT)
            self.assertNotIn(b'secret',wire)
            self.assertNotIn('secret',str(run.call_args.args[0]))
            self.assertTrue(wire.endswith(b'opaque'))

    @unittest.skipUnless(os.getenv('JOB_IMAGE'), 'requires a built job image')
    def test_disposable_image(self):
        for frontend in (False, True):
            data, head = fixture(frontend)
            report = json.loads(job.container(data, os.environ['JOB_IMAGE'], action=True))
            self.assertEqual(report['head'], head)
            self.assertTrue(report['findings'])
