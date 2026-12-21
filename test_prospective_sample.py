"""Validate the frozen sample without fetching or running external code in CI."""
import hashlib
import json
from pathlib import Path
import unittest

from evaluate_accuracy import evidence

BASE = Path(__file__).parent / 'evaluation' / 'tsc'


class ProspectiveSample(unittest.TestCase):
    def test_cohort_and_denominator(self):
        data = (BASE / 'sample.json').read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(),
                         '426f008789e34aaaac8cb4ae5a3e9f36e065649c990253a0e1b322940df87a50')
        sample = json.loads(data)
        prs = [r['pr'] for r in sample]
        self.assertEqual(len(set(prs)), len(sample))
        reference = json.loads((BASE / 'compiler.json').read_text())
        labels = json.loads((BASE / 'labels.json').read_text())
        self.assertEqual([r['pr'] for r in labels], prs)
        for case, label in zip(sample, labels):
            for key in ('base', 'head'):
                self.assertEqual(label[key], case[key])
                self.assertIn(case[key], reference)
            if label['status'] != 'compiled':
                self.assertIsNone(label['expected'])
        modes = json.loads((BASE / 'results.json').read_text())
        self.assertEqual(set(modes), {'installed_types', 'without_types'})
        for result in modes.values():
            rows = result['results']
            self.assertEqual([r['pr'] for r in rows], prs)
            self.assertEqual(result['cases'], len(sample))
            self.assertEqual(result['abstentions'], sum(r['incomplete'] for r in rows))
            self.assertEqual(result['scored'], sum(r['scored'] for r in rows))
            for row, label in zip(rows, labels):
                self.assertEqual(row['scored'], label['expected'] is not None)
            for metric in ('tp', 'fp', 'fn'):
                self.assertEqual(result[metric], sum(len(r[metric]) for r in rows if r['scored']))
            for key, value in evidence(result).items():
                if isinstance(value, tuple):
                    for x, y in zip(result[key], value):
                        self.assertAlmostEqual(x, y)
                else:
                    self.assertEqual(result[key], value)

    def test_import_replay_preserves_denominators_and_original_predictions(self):
        before = json.loads((BASE/'results.json').read_text())
        after = json.loads((BASE/'import-replay.json').read_text())
        for mode in before:
            old, new = before[mode], after[mode]
            for key in ('cases','scored','tp','fp','fn','precision_gate_passed'):
                self.assertEqual(old[key],new[key])
            self.assertEqual(new['abstentions'],sum(row['incomplete'] for row in new['results']))
            for a,b in zip(old['results'],new['results'],strict=True):
                for key in ('pr','predictions','scored'):
                    self.assertEqual(a[key],b[key])
                self.assertEqual(b['gaps'],len(b['gap_details']))
                self.assertNotIn('failure',b)
        supplemental = json.loads((BASE/'supplement-results.json').read_text())
        self.assertEqual([r['pr'] for r in supplemental],
                         [r['pr'] for r in after['installed_types']['results'] if 'consola/' in r['pr']])


class FrozenInstallInputs(unittest.TestCase):
    def test_npm_locks_match_reference_and_stage_on_clean_runner(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from evaluation.tsc import disk

        records = json.loads((BASE / 'compiler.json').read_text())
        npm = {sha: row for sha, row in records.items() if row['lock'] == 'package-lock.json'}
        mapping = {sha: row['inputs'] for sha, row in npm.items()}
        self.assertEqual(len(set(mapping.values())), 7)
        with TemporaryDirectory() as tmp, patch.object(disk, 'WORK', Path(tmp)), \
                patch.object(disk, 'HERE', Path(tmp)):
            root = Path(tmp)
            (root / 'compiler.json').write_text(json.dumps(npm))
            (root / 'npm-locks').symlink_to(BASE / 'npm-locks', target_is_directory=True)
            for key in set(mapping.values()):
                (root / 'installs' / key).mkdir(parents=True)
            disk.stage_reference_locks(mapping)
            disk.stage_reference_locks(mapping)
            for row in npm.values():
                lock = root / 'installs' / row['inputs'] / row['lock']
                self.assertEqual(hashlib.sha256(lock.read_bytes()).hexdigest(), row['lock_sha256'])
            lock.write_bytes(b'{}')
            with self.assertRaisesRegex(ValueError, 'Stale npm lock'):
                disk.stage_reference_locks(mapping)
            with self.assertRaisesRegex(ValueError, 'mapping changed'):
                disk.stage_reference_locks({})

    def test_reference_install_requires_success_and_modules(self):
        import subprocess
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from evaluation.tsc import disk

        with TemporaryDirectory() as tmp, patch.object(disk, 'WORK', Path(tmp)), \
                patch.dict(disk.os.environ, BRANCHLENS_PRIVILEGED_SANDBOX='0'), \
                patch.object(disk.subprocess, 'run') as run:
            folder = Path(tmp)/'installs'/'fixture'
            folder.mkdir(parents=True)
            lock = folder/'package-lock.json'
            lock.write_bytes(b'{}')
            run.return_value.returncode = 1
            with self.assertRaisesRegex(RuntimeError, r'fixture: exit 1.*fixture\.log'):
                disk.install_reference('fixture')
            args = run.call_args.args[0]
            pos = args.index(str(lock))
            self.assertEqual(args[pos-1:pos+2], ['--ro-bind', str(lock), '/work/package-lock.json'])
            self.assertEqual(args[args.index('npm'):][:2], ['npm', 'ci'])
            run.side_effect = subprocess.TimeoutExpired('npm', 400)
            with self.assertRaisesRegex(RuntimeError, 'timeout'):
                disk.install_reference('fixture')
            run.side_effect = None
            run.return_value.returncode = 0
            with self.assertRaisesRegex(RuntimeError, 'node_modules'):
                disk.install_reference('fixture')
            self.assertFalse((folder/'success').exists())
            modules = folder/'node_modules'
            modules.mkdir()
            disk.install_reference('fixture')
            run.reset_mock()
            disk.install_reference('fixture')
            modules.rmdir()
            with self.assertRaisesRegex(RuntimeError, 'clean tsc-work'):
                disk.install_reference('fixture')
            run.assert_not_called()
