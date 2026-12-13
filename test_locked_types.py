import base64
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from ci.runner import should_prepare
from isolated_review import review
import locked_types as types
from offline_job import action_review, fetch_request


def archive(version, extra='index.d.ts'):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode='w:gz') as tar:
        kind = 'number' if version == '1.0.0' else 'string'
        for name, source in {
            'package.json': json.dumps(dict(name='lib', version=version, types='index.d.ts')),
            extra: f'export declare function f(x: {kind}): void;',
            'postinstall.js': 'throw Error()',
        }.items():
            entry = tarfile.TarInfo('package/'+name)
            entry.size = len(source.encode())
            tar.addfile(entry, io.BytesIO(source.encode()))
    raw = data.getvalue()
    return ('lib', version, 'sha512-'+base64.b64encode(hashlib.sha512(raw).digest()).decode()), raw


def fixture(pins, code, *, locked=True):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)

        def git(*args, data=None):
            return subprocess.check_output(['git', '-C', tmp, *args], input=data,
                                           env=dict(os.environ, GIT_PROTOCOL='version=2'))
        git('init', '-q')
        (root/'tsconfig.json').write_text('{"compilerOptions":{"module":"ESNext","moduleResolution":"bundler"}}')
        commits = []
        for i, pin in enumerate(pins):
            name, version, integrity = pin
            (root/'app.ts').write_text(code + f' // {i}')
            manifest = dict(dependencies={name: version})
            (root/'package.json').write_text(json.dumps(manifest))
            record = dict(version=version, integrity=integrity, resolved=types.url(pin))
            lock = dict(lockfileVersion=3, packages={'': manifest, 'node_modules/'+name: record})
            if locked:
                (root/'package-lock.json').write_text(json.dumps(lock))
            git('add', '.')
            git('-c', 'user.name=test', '-c', 'user.email=test@example.org', 'commit', '-qm', 'test')
            commits.append(git('rev-parse', 'HEAD').decode().strip())
        wire = git('upload-pack', '--stateless-rpc', tmp, data=fetch_request(*commits))
        return json.dumps(dict(base=commits[0], head=commits[1], config=None)).encode()+b'\n'+wire


class LockedTests(unittest.TestCase):
    def test_revision_specific(self):
        packages = dict(archive(v) for v in ('1.0.0', '2.0.0'))
        data = fixture(packages, "import {f} from 'lib'; f(1);")
        pins = review(io.BytesIO(data), 'plan')
        self.assertEqual(pins, list(packages))
        with patch.object(types, 'download', side_effect=packages.__getitem__):
            bundle = types.fetch_bundle(pins)

        def analyze(payload):
            return review(io.BytesIO(len(payload).to_bytes(4, 'big')+payload+data), 'prepared')
        result = analyze(bundle)
        self.assertEqual(result['dependency_preparation']['status'], 'direct')
        self.assertTrue(result['incomplete'] or result['findings'], result)
        self.assertTrue(result['findings'] or any('2345' in gap for gap in result['analysis_gaps']), result)
        corrupt = analyze(bundle[:-1]+b'x')
        self.assertEqual(corrupt['dependency_preparation']['status'], 'unavailable')
        self.assertEqual(corrupt['decision'], 'incomplete')

    def test_registry_and_paths(self):
        pin, data = archive('1.0.0')
        self.assertEqual(set(types.declarations(data, pin)), {'package.json', 'index.d.ts'})
        with patch.object(types, 'download') as download, self.assertRaises(ValueError):
            types.fetch_bundle([pin, ('../lib', *pin[1:])])
        download.assert_not_called()
        dotted, data = archive('1.0.0', './dist/index.d.ts')
        self.assertIn('dist/index.d.ts', types.declarations(data, dotted))
        bad, data = archive('1.0.0', '../escape.d.ts')
        with self.assertRaises(ValueError):
            types.declarations(data, bad)
        with self.assertRaises(ValueError):
            types.plan({'dependencies': {'lib': '1'}}, None, None, set())

    def test_pnpm_scope_and_stale_lock(self):
        pin, _ = archive('1.0.0')
        manifest = {'dependencies': {'lib': '^1'}}
        lock = {'lockfileVersion': '9.0',
                'importers': {'.': {'dependencies': {'lib': {'specifier': '^1', 'version': '1.0.0'}}}},
                'packages': {'lib@1.0.0': {'resolution': {'integrity': pin[2]}}},
                'snapshots': {'lib@1.0.0': {}}}
        self.assertEqual(types.plan(manifest, None, json.dumps(lock), {'lib'}), [pin])
        manifest['dependencies']['lib'] = '^2'
        with self.assertRaises(ValueError):
            types.plan(manifest, None, json.dumps(lock), {'lib'})

    def test_public_only(self):
        with patch.dict(os.environ, BRANCHLENS_PREPARE='auto'):
            self.assertFalse(should_prepare({}))
            for visibility in ('private', 'internal', 'public'):
                event = {'repository': {'visibility': visibility}}
                self.assertEqual(should_prepare(event), visibility == 'public')
        with patch.dict(os.environ, BRANCHLENS_PREPARE='off'):
            self.assertFalse(should_prepare(event))

    @unittest.skipUnless(os.getenv('JOB_IMAGE'), 'needs disposable image')
    def test_container(self):
        pin = ('is-unicode-supported', '2.1.0',
               'sha512-mE00Gnza5EEB3Ds0HfMyllZzbBrmLOX3vfWoj9A9PEnTfratQ/BcaJOuMhnkhjXvb2+FkY3VuHqtAGpTPmglFQ==')
        data = fixture([pin, pin], "import check from 'is-unicode-supported'; check();")
        report = action_review(data, os.environ['JOB_IMAGE'], prepare=True)
        self.assertEqual(report['dependency_preparation']['status'], 'direct', report)
        self.assertFalse(report['incomplete'], report)
