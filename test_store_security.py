import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from store import init, transaction, receive


class StoreSecurityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / 'data'
        init(self.root)

    @unittest.skipUnless(os.name == 'posix', 'POSIX permissions')
    def test_permissions(self):
        self.assertEqual((self.root.stat().st_mode & 0o777), 0o700)
        self.assertEqual(((self.root / 'impact.sqlite').stat().st_mode & 0o777), 0o600)

    def test_rollback_and_close(self):
        with self.assertRaises(RuntimeError):
            with transaction(self.root) as db:
                db.execute("insert into cache values('key','value')")
                raise RuntimeError('rollback')
        with self.assertRaises(sqlite3.ProgrammingError):
            db.execute('select 1')
        with transaction(self.root) as check:
            self.assertEqual(check.execute('select count(*) from cache').fetchone()[0], 0)

    def test_duplicate_delivery_does_not_restore_removed_repo(self):
        payload = dict(action='created', installation=dict(id=1),
                       repositories=[dict(full_name='owner/repo')])
        with transaction(self.root) as db:
            receive(db, 'created', 'installation', payload)
            receive(db, 'deleted', 'installation',
                    dict(action='deleted', installation=dict(id=1)))
            receive(db, 'created', 'installation', payload)
            self.assertEqual(db.execute('select count(*) from repos').fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
