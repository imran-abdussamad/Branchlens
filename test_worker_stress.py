import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import worker
from store import init, receive, transaction


class WorkerStress(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        init(self.root)

    def test_concurrent_duplicate_deliveries(self):
        payload=dict(action='opened',installation=dict(id=1),
                     repository=dict(full_name='owner/repo'),number=1)
        def send(n):
            with transaction(self.root) as db:
                receive(db,str(n % 20),'pull_request',payload)
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(send,range(200)))
        with transaction(self.root) as db:
            self.assertEqual(db.execute('select count(*) from deliveries').fetchone()[0],20)
            self.assertEqual(db.execute('select count(*) from jobs').fetchone()[0],20)
        seen=[]
        with patch.object(worker,'process',side_effect=lambda root,db,job: seen.append(job['id'])):
            while worker.run_once(self.root):
                pass
        self.assertEqual(len(seen),20)
        self.assertEqual(len(set(seen)),20)
        with transaction(self.root) as db:
            self.assertEqual(db.execute("select count(*) from jobs where state='done' and attempts=1").fetchone()[0],20)

    def test_interrupted_jobs_recovery(self):
        with transaction(self.root) as db:
            db.executemany("insert into jobs(delivery,repo,num,state,attempts) values(?,'owner/repo',1,'running',?)",[('a',1),('b',5)])
        with worker.worker_lock(self.root):
            worker.recover_interrupted(self.root)
        with transaction(self.root) as db:
            rows=[tuple(row) for row in db.execute('select state,attempts,error from jobs order by id')]
        self.assertEqual(rows,[('queued',1,'Interrupted'),('failed',5,'Interrupted')])

    def test_stop_between_jobs(self):
        stop=threading.Event()
        with transaction(self.root) as db:
            db.executemany("insert into jobs(delivery,repo,num,state) values(?,'owner/repo',1,'queued')",[('a',),('b',)])
        with patch.object(worker,'process',side_effect=lambda *args: stop.set()):
            worker.run(self.root,stop)
        with transaction(self.root) as db:
            self.assertEqual([r[0] for r in db.execute('select state from jobs order by id')],['done','queued'])

    def test_transient_poll_failure(self):
        stop=threading.Event()
        attempts=[]
        def poll(root):
            attempts.append(root)
            if len(attempts)==1:
                raise RuntimeError('temporary failure')
            stop.set()
            return False
        with patch.object(worker,'run_once',side_effect=poll):
            with patch.object(stop,'wait',return_value=False):
                worker.run(self.root,stop)
        self.assertEqual(len(attempts),2)
        self.assertTrue(stop.is_set())
