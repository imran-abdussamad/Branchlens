import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import github
import worker
from store import init, transaction


class WorkerReliability(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        init(self.root)
        with transaction(self.root) as db:
            db.execute("insert into jobs(delivery,repo,num,state) values('test','owner/repo',1,'queued')")

    def job(self):
        with transaction(self.root) as db:
            return dict(db.execute('select * from jobs').fetchone())

    def test_successful_job(self):
        with patch.object(worker, 'process'):
            self.assertTrue(worker.run_once(self.root))
            self.assertFalse(worker.run_once(self.root))
        self.assertEqual(self.job()['state'], 'done')
        self.assertEqual(self.job()['attempts'], 1)

    def test_retry_and_terminal_failure(self):
        with patch.object(worker, 'process', side_effect=RuntimeError('secret')):
            self.assertTrue(worker.run_once(self.root))
            self.assertEqual(self.job()['state'], 'queued')
            self.assertEqual(self.job()['error'], 'RuntimeError')
            self.assertFalse(worker.run_once(self.root))
            with transaction(self.root) as db:
                db.execute('update jobs set attempts=4,available=0')
            self.assertTrue(worker.run_once(self.root))
            self.assertEqual(self.job()['state'], 'failed')
            self.assertFalse(worker.run_once(self.root))

    @unittest.skipUnless(os.name == 'posix', 'POSIX file locks')
    def test_worker_exclusion(self):
        with worker.worker_lock(self.root):
            with self.assertRaises(BlockingIOError):
                with worker.worker_lock(self.root):
                    pass
        with worker.worker_lock(self.root):
            pass

    def test_scoped_installation_token(self):
        with patch.dict(os.environ, GITHUB_APP_ID='1', GITHUB_PRIVATE_KEY='key'), patch.object(github.subprocess,'check_output',return_value=b'sig'), patch.object(github,'api',return_value={'token':'test'}) as api:
            self.assertEqual(github.installation_token(2,'owner/repo'),'test')
            self.assertEqual(api.call_args.args[2], {'repositories':['repo'],'permissions':{'pull_requests':'read','checks':'write'}})
            self.assertEqual(github.installation_token(2,'owner/repo',transfer=True),'test')
            self.assertEqual(api.call_args.args[2], {'repositories':['repo'],'permissions':{'contents':'read'}})
