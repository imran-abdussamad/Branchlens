import unittest
import os
from unittest.mock import patch

import test_core_regressions as fixtures
from symbol_core import analyze_core
from test_core_projects import run


class Consumers(unittest.TestCase):
    def test_unlisted_test_importing_source(self):
        base = {
            'tsconfig.json': '{"include":["src"],"compilerOptions":{"strict":true,"rootDir":"src"}}',
            'src/index.ts': 'export function f(x: number) {}',
            'tests/consumer.ts': "import { f } from '../src/index';\nf(1);",
        }
        report = run(base, {**base, 'src/index.ts': 'export function f(x: string) {}'})
        self.assertEqual([(f['path'], f['line']) for f in report['findings']],
                         [('tests/consumer.ts', 2)], report)
        self.assertFalse(report['incomplete'], report)

    def test_other_existing_error_does_not_mask_unique_call(self):
        base = {'a.ts': "function f(x: number) {}\nf('a');\nf(1);"}
        result = run(base, {'a.ts': base['a.ts'].replace('number', 'boolean')})
        self.assertEqual([f['line'] for f in result['findings']], [3], result)

    def test_ambiguous_duplicate_call(self):
        source = "function f(x: number) {}\nf(1);\nf(1);"
        result = run({'a.ts': source}, {'a.ts': source.replace('number', 'string')})
        self.assertFalse(result['findings'])
        self.assertTrue(result['incomplete'])

    def test_default_project_does_not_compile_dependency_declarations_as_roots(self):
        files = {'a.ts': 'const value: number = hidden;',
                 'node_modules/unused/index.d.ts': 'declare const hidden: number;'}
        report = run(files, files)
        self.assertTrue(any('hidden' in gap for gap in report['analysis_gaps']), report)

    def test_identical_calls_in_distinct_named_callbacks(self):
        source = """declare function register(label: string, cb: () => void): void;
class A { listen(){} }
class B extends A {}
const obj = new B();
register('one', () => obj.listen());
register('two', () => obj.listen());"""
        result = run({'a.ts': source}, {'a.ts': source.replace('extends A', '')})
        self.assertEqual([f['line'] for f in result['findings']], [5, 6], result)


class RevisionDeclarations(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.CoreRegressions()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.base = self.f.commit({'a.ts': "import {f} from 'pkg';\nf(1);"})
        self.head = self.f.commit({'package.json': '{"name":"app"}'})
        self.root = self.f.root / 'trusted'
        for sha, parameter in ((self.base, 'number'), (self.head, 'string')):
            folder = self.root / sha / 'node_modules' / 'pkg'
            folder.mkdir(parents=True)
            (folder / 'index.d.ts').write_text(f'export function f(x: {parameter}): void;')
        env = patch.dict(os.environ, BRANCHLENS_TYPES_BY_REVISION=str(self.root))
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop('BRANCHLENS_DEPENDENCY_ROOT', None)

    def test_same_call_different_installed_types(self):
        report = analyze_core(self.f.repo, self.base, self.head)
        self.assertEqual([f['line'] for f in report['findings']], [2], report)
        self.assertFalse(report['incomplete'], report)

    def test_missing_head_declarations(self):
        os.environ['BRANCHLENS_TYPES_BY_REVISION'] = str(self.root / 'absent')
        report = analyze_core(self.f.repo, self.base, self.head)
        self.assertTrue(report['incomplete'])
        self.assertTrue(any(self.head in gap for gap in report['analysis_gaps']))

    def test_shared_and_revision_input_conflict(self):
        os.environ['BRANCHLENS_DEPENDENCY_ROOT'] = str(self.root)
        with self.assertRaises(ValueError):
            analyze_core(self.f.repo, self.base, self.head)

    def test_generated_declaration_has_separate_bounded_budget(self):
        declaration = self.root / self.head / 'node_modules/pkg/index.d.ts'
        content = declaration.read_text()
        declaration.write_text(content.ljust(2_350_000))
        report = analyze_core(self.f.repo,self.base,self.head)
        self.assertFalse(report['incomplete'],report)
        self.assertEqual([f['line'] for f in report['findings']], [2])
        declaration.write_text(content.ljust(3_000_001))
        report = analyze_core(self.f.repo,self.base,self.head)
        self.assertTrue(report['incomplete'])
        self.assertTrue(any('exceeds file limit' in g for g in report['analysis_gaps']))
