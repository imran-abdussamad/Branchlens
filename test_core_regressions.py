import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_tools import query
from ci.selected import plan
from engine import analyze
from gitlab import gate, render
from store import DEFAULT, init, transaction
from symbol_core import analyze_core

CALLER = "import {f} from './a';\nexport const x = f(1);\n"
ONE_ARG = 'export function f(a:number){return a}\n'
TWO_ARGS = 'export function f(a:number,b:number){return a+b}\n'


class CoreRegressions(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.repo = self.root / 'repo'
        self.repo.mkdir()
        self.git('init', '-q')

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.repo), '-c', 'user.name=t', '-c', 'user.email=t@t', *args]).decode().strip()

    def commit(self, files):
        for name, text in files.items():
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        self.git('add', '-A')
        self.git('commit', '-qm', 'change', '--allow-empty')
        return self.git('rev-parse', 'HEAD')

    def review(self, before, after):
        base = self.commit(before)
        head = self.commit(after)
        return query(self.repo, self.root / 'cache', 'impact_of_diff', {'base': base, 'head': head})

    def sites(self, report):
        return [(f['path'], f['line']) for f in report['findings']]

    def test_duplicate_calls_unchanged_file(self):
        source = "import {f} from './a';\nf(1);\nf(1);\n"
        result = self.review({'a.ts': ONE_ARG, 'b.ts': source}, {'a.ts': TWO_ARGS})
        self.assertEqual(sorted((f['path'], f['line']) for f in result['findings']),
                         [('b.ts', 2), ('b.ts', 3)])
        self.assertFalse(result['incomplete'])

    def test_duplicate_calls_ambiguous(self):
        source = "import {f} from './a';\nf(1);\nf(1);\n"
        same_line = "import {f} from './a';\nf(1); f(1);\n"
        result = self.review({'a.ts': ONE_ARG, 'b.ts': source, 'c.ts': same_line},
                             {'a.ts': TWO_ARGS, 'b.ts': source+'// edited\n'})
        self.assertEqual(result['findings'], [])
        self.assertTrue(result['incomplete'])

    def test_interface_change_breaks_caller_of_unchanged_function(self):
        report = self.review(
            {'a.ts': 'export interface O{a:number}\nexport function f(o:O){return o.a}\n',
             'b.ts': "import {f} from './a';\nexport const x = f({a:1});\n"},
            {'a.ts': 'export interface O{a:number;b:number}\nexport function f(o:O){return o.a}\n'})
        self.assertEqual(self.sites(report), [('b.ts', 2)], report)
        self.assertEqual(report['decision'], 'review')

    def test_object_property_type_change(self):
        report = self.review(
            {'a.ts': 'export interface O{a:number}\nexport function f(o:O){return o.a}\n',
             'b.ts': "import {f} from './a';\nexport const x = f({a:1});\n"},
            {'a.ts': 'export interface O{a:string}\nexport function f(o:O){return o.a}\n'})
        self.assertEqual(self.sites(report), [('b.ts', 2)], report)

    def test_constructor_change(self):
        report = self.review(
            {'a.ts': 'export class C{constructor(a:number){}}\n',
             'b.ts': "import {C} from './a';\nexport const x = new C(1);\n"},
            {'a.ts': 'export class C{constructor(a:number,b:number){}}\n'})
        self.assertEqual(self.sites(report), [('b.ts', 2)], report)
        self.assertEqual(report['findings'][0]['symbol'], 'C')

    def test_nested_call_reports_only_the_broken_call(self):
        report = self.review(
            {'a.ts': ONE_ARG, 'w.ts': 'export function wrap(n:number){return n}\n',
             'b.ts': "import {f} from './a';\nimport {wrap} from './w';\nexport const x = wrap(\n  f(1));\n"},
            {'a.ts': TWO_ARGS})
        self.assertEqual(self.sites(report), [('b.ts', 4)], report)

    def test_error_outside_a_call_is_incomplete_not_clear(self):
        report = self.review(
            {'a.ts': 'export interface O{a:number}\n',
             'b.ts': "import {O} from './a';\nexport const x: O = {a:1};\n"},
            {'a.ts': 'export interface O{a:number;b:number}\n'})
        self.assertEqual(report['findings'], [])
        self.assertEqual(report['decision'], 'incomplete')
        self.assertTrue(any('b.ts:2' in gap for gap in report['analysis_gaps']), report)

    def test_syntax_error_is_not_clear(self):
        report = self.review({'a.ts': ONE_ARG}, {'a.ts': 'export function f(a:number){return a\n'})
        self.assertEqual(report['decision'], 'incomplete', report)

    def test_base_branch_changes_are_not_attributed_to_the_pull_request(self):
        fork = self.commit({'a.ts': ONE_ARG, 'b.ts': CALLER})
        base_tip = self.commit({'c.ts': 'export const c: number = 1;\n'})
        self.git('checkout', '-q', '-b', 'topic', fork)
        self.commit({'c.ts': "export const c: number = 'wrong';\n"})
        self.git('checkout', '-q', '--detach', fork)
        head = self.commit({'d.ts': 'export const d = 1;\n'})
        report = query(self.repo, self.root / 'cache', 'impact_of_diff', {'base': base_tip, 'head': head})
        self.assertEqual(report['base'], fork)
        self.assertEqual(report['decision'], 'no_detected_breakage', report)

    def test_large_lockfile_is_ignored(self):
        lock = json.dumps({'x': 'y' * 2_100_000})
        report = self.review({'a.ts': ONE_ARG, 'b.ts': CALLER, 'package-lock.json': lock}, {'a.ts': TWO_ARGS})
        self.assertEqual(self.sites(report), [('b.ts', 2)], report)
        self.assertEqual(report['analysis_gaps'], [])

    def test_other_large_json_is_a_gap(self):
        data = json.dumps({'x': 'y' * 2_100_000})
        report = self.review({'a.ts': ONE_ARG, 'b.ts': CALLER, 'data.json': data}, {'a.ts': TWO_ARGS})
        self.assertEqual(self.sites(report), [('b.ts', 2)], report)
        self.assertTrue(any('data.json' in gap for gap in report['analysis_gaps']), report)

    def test_hosted_report_survives_analyzer_limit(self):
        base = self.commit({'a.ts': ONE_ARG, 'b.ts': CALLER})
        head = self.commit({'a.ts': TWO_ARGS})
        state = self.root / 'state'
        init(state)
        with patch('symbol_core.MAX_FILE_BYTES', 10), transaction(state) as db:
            report = analyze(self.repo, base, head, DEFAULT, db)
        self.assertTrue(report['caller_review']['analysis_gaps'])
        self.assertEqual(report['risk_gate']['conclusion'], 'neutral')

    def test_hosted_removed_reference_blocks_without_a_score(self):
        base = self.commit({'a.ts': ONE_ARG, 'b.ts': CALLER})
        head = self.commit({'a.ts': 'export const unrelated = 1;\n'})
        state = self.root / 'state'
        init(state)
        with transaction(state) as db:
            report = analyze(self.repo, base, head,
                             dict(DEFAULT, risk_gate={'mode':'enforce', 'threshold':100}), db)
        self.assertIn('Removed symbol reference', {f['rule'] for f in report['caller_review']['findings']})
        self.assertEqual(report['risk_gate']['conclusion'], 'failure')

    def test_hosted_clean_core_ignores_legacy_signals(self):
        base = self.commit({'a.ts': ONE_ARG, 'b.ts': CALLER})
        head = self.commit({'a.ts': TWO_ARGS, 'b.ts': CALLER.replace('f(1)', 'f(1,2)')})
        state = self.root / 'state'
        init(state)
        with transaction(state) as db:
            report = analyze(self.repo, base, head,
                             dict(DEFAULT, risk_gate={'mode':'enforce', 'threshold':1}), db)
        self.assertTrue(report['findings'])
        self.assertEqual(report['risk_gate']['conclusion'], 'success')

    def test_limit_still_applies_to_source(self):
        base = self.commit({'a.ts': ONE_ARG})
        with patch('symbol_core.MAX_FILE_BYTES', 10), self.assertRaises(RuntimeError):
            analyze_core(self.repo, base, base)

    def test_selection_and_gitlab_accept_core_report(self):
        report = self.review(
            {'a.ts': ONE_ARG, 'a.test.ts': CALLER},
            {'a.ts': TWO_ARGS})
        self.assertEqual(plan(report), ({'include': [{'id': 1, 'path': 'a.test.ts'}]}, 1))
        self.assertIn('a.test.ts:2', render(report))
        self.assertFalse(gate(report, None))
        self.assertTrue(gate(report, {'risk_gate': {'mode': 'enforce'}}))

    def test_removed_symbol_does_not_select_a_deleted_test(self):
        base = self.commit({'a.ts': ONE_ARG, 'a.test.ts': CALLER})
        (self.repo / 'a.test.ts').unlink()
        head = self.commit({'a.ts': 'export const other = 1;\n'})
        report = query(self.repo, self.root / 'cache', 'impact_of_diff', {'base': base, 'head': head})
        self.assertEqual(report['tests'], [], report)


if __name__ == '__main__':
    unittest.main()
