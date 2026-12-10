from contextlib import closing
from pathlib import Path
import sqlite3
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
