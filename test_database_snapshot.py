from contextlib import closing
from pathlib import Path
import sqlite3
import os
from unittest.mock import patch
import time
from operations import maintain, DAY
from store import transaction
from worker import run_once
import tempfile
import unittest

from database_snapshot import copy_snapshot
from store import connect, init


class SnapshotTests(unittest.TestCase):
    def test_restore_committed_wal_and_preserve_existing_destination(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            init(root)
            backup = root / 'backup.sqlite'
            restored = root / 'restored'
            restored.mkdir()
            with closing(connect(root)) as live:
                live.execute("insert into deliveries values ('committed', 1)")
                live.commit()
                live.execute("insert into deliveries values ('pending', 2)")
                copy_snapshot(root / 'impact.sqlite', backup)
            copy_snapshot(backup, restored / 'impact.sqlite')
            with closing(connect(restored)) as db:
                self.assertEqual([row[0] for row in db.execute('select id from deliveries')], ['committed'])
            self.assertEqual(backup.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                copy_snapshot(backup, restored / 'impact.sqlite')

    def test_invalid_input_does_not_publish(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'invalid').write_bytes(b'invalid sqlite')
            with self.assertRaises(sqlite3.DatabaseError):
                copy_snapshot(root / 'invalid', root / 'backup')
            self.assertFalse((root / 'backup').exists())

    def test_scheduled_backup_restore_drill(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, BRANCHLENS_BACKUP_DIR=''):
            root = Path(directory)
            init(root)
            with transaction(root) as db:
                db.execute("insert into repos values('org/project',1,'{}')")
                db.execute("insert into reports(repo,num,title,head,data,created) values('org/project',4,'check','sha','{}',1)")
                db.execute("insert into jobs(delivery,repo,num,state) values('saved','org/project',4,'queued')")
            now = int(time.time())
            maintain(root, now)
            first = root/'backups'/f'branchlens-{now}.sqlite'
            restored = root/'restored'
            restored.mkdir()
            copy_snapshot(first, restored/'impact.sqlite')
            init(restored)
            with transaction(restored) as db:
                self.assertEqual(db.execute('pragma integrity_check').fetchone()[0], 'ok')
                self.assertEqual(db.execute('select head from reports where num=4').fetchone()[0], 'sha')
            with patch('worker.process',return_value='complete') as run:
                self.assertTrue(run_once(restored))
                run.assert_called_once()
            with transaction(restored) as db:
                self.assertEqual(db.execute('select state from jobs').fetchone()[0],'done')
            with transaction(root) as db:
                self.assertEqual(db.execute('select state from jobs').fetchone()[0],'queued')
            maintain(root,now+15*DAY)
            self.assertFalse(first.exists())
            self.assertEqual(len(list((root/'backups').glob('*.sqlite'))),1)
