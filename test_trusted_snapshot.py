import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import trusted_snapshot as trusted
from isolated_review import review
from offline_job import action_review
from test_locked_types import archive, fixture

CODE = "import {f} from 'lib'; f(1);"
PINS = [archive(version)[0] for version in ('1.0.0', '2.0.0')]


def provision(directory, version, kind):
    with tempfile.TemporaryDirectory() as tmp:
        tree = Path(tmp)
        lib = tree/'node_modules'/'lib'
        lib.mkdir(parents=True)
        (lib/'package.json').write_text(json.dumps(dict(name='lib', version=version, types='index.d.ts')))
        (lib/'index.d.ts').write_text(f'export declare function f(x: {kind}): void;')
        (lib/'index.js').write_text('throw Error()')
        manifest = tree/'package.json'
        manifest.write_text(json.dumps(dict(dependencies={'lib': version})))
        return trusted.build(manifest, tree, directory)


class SnapshotTests(unittest.TestCase):
    def test_both_manifests_required(self):
        data = fixture(PINS, CODE, locked=False)
        with tempfile.TemporaryDirectory() as tmp, patch.object(trusted, 'DIRECTORY', Path(tmp)):
            base = provision(Path(tmp), '1.0.0', 'number')
            report = review(io.BytesIO(data), 'snapshots')
            self.assertEqual(report['decision'], 'incomplete')
            head = provision(Path(tmp), '2.0.0', 'string')
            report = review(io.BytesIO(bytes(4)+data), 'prepared')
            info = report['dependency_preparation']
            self.assertEqual(info['status'], 'snapshot')
            self.assertNotEqual(info['base_manifest'], info['head_manifest'])
            self.assertTrue(report['findings'] or any('2345' in g for g in report['analysis_gaps']), report)
            head.write_bytes(base.read_bytes())
            report = review(io.BytesIO(data), 'snapshots')
            self.assertEqual(report['dependency_preparation']['status'], 'unavailable')
            self.assertTrue(report['incomplete'])
            head.write_bytes(b'broken')
            with self.assertRaises(OSError):
                trusted.read(Path(tmp), json.dumps(dict(dependencies={'lib': '2.0.0'})).encode())

    def test_filter_and_limits(self):
        raw = json.dumps(dict(dependencies={'lib': '1.0.0'})).encode()
        with tempfile.TemporaryDirectory() as tmp:
            target = provision(Path(tmp), '1.0.0', 'number')
            digest, files = trusted.read(Path(tmp), raw)
            self.assertEqual(target.name, digest+'.json.gz')
            self.assertEqual(set(files), {'node_modules/lib/package.json', 'node_modules/lib/index.d.ts'})
            with self.assertRaises(ValueError):
                trusted.read(Path(tmp), raw+b' ')
            with self.assertRaises(FileExistsError):
                provision(Path(tmp), '1.0.0', 'string')
        for path in ('node_modules/../a.d.ts', 'app.ts', 'node_modules/lib/index.js'):
            with self.assertRaises(ValueError):
                trusted.validate({path: 'x'})
        with patch.object(trusted, 'MAX_SNAPSHOT_BYTES', 1), self.assertRaises(ValueError):
            trusted.validate({'node_modules/lib/index.d.ts': 'xx'})

    def test_offline_never_calls_client(self):
        with patch('offline_job.container', return_value=b'{}') as container, patch('offline_job.exchange') as client:
            action_review(b'data', 'image', snapshots=True)
            container.assert_called_once_with(b'data', 'image', action=True, stage='snapshots')
            client.assert_not_called()

    @unittest.skipUnless(os.getenv('JOB_IMAGE'), 'needs disposable image')
    def test_offline_container(self):
        data = fixture([PINS[0]]*2, CODE, locked=False)
        report = action_review(data, os.environ['JOB_IMAGE'], snapshots=True)
        self.assertEqual(report['dependency_preparation']['status'], 'snapshot', report)
        self.assertFalse(report['incomplete'], report)
