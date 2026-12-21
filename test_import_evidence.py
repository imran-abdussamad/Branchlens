import json
import unittest

from test_core_projects import run
from risk_gate import evaluate


class ImportEvidence(unittest.TestCase):
    def test_missing_on_both_revisions_stays_incomplete(self):
        files = {'package.json': '{}',
                 'src/utils/format.ts': 'import {vsprintf} from "printj";'}
        report = run(files, files)
        item, = report['unresolved_imports']
        self.assertEqual(item['revisions'], ['base', 'head'])
        self.assertEqual((item['path'], item['line']), ('src/utils/format.ts', 1))
        self.assertEqual(item['specifier'], 'printj')
        self.assertEqual(item['state'], 'unlisted')
        self.assertIn('absent from package.json', report['analysis_gaps'][0])
        self.assertEqual(report['decision'], 'incomplete')
        self.assertTrue(evaluate({'caller_review': report}, {
            'risk_gate': {'mode': 'enforce', 'block_incomplete': True}})['blocked'])

    def test_nearest_manifest_and_scoped_subpath_per_revision(self):
        pkg = json.dumps({'peerDependencies': {'@acme/lib': '*'}})
        base = {'package.json': pkg, 'sub/package.json': '{}',
                'sub/src/a.ts': 'import {f} from "@acme/lib/api";'}
        report = run(base, {**base, 'sub/package.json': pkg})
        rows = report['unresolved_imports']
        self.assertEqual([(r['revisions'], r['manifest'], r['state']) for r in rows],
                         [(['base'], 'sub/package.json', 'unlisted'),
                          (['head'], 'sub/package.json', 'declared')])
        self.assertTrue(report['incomplete'])

    def test_relative_import_is_not_a_package(self):
        report = run({'a.ts': ''}, {'a.ts': 'import {f} from "./gone";'})
        self.assertEqual(report['unresolved_imports'], [])
        self.assertTrue(report['incomplete'])

    def test_changed_error_on_unchanged_line_is_not_baselined(self):
        base = {'a.ts': 'export const x = 42;',
                'b.ts': 'import {x} from "./a";\nconst y: boolean = x;'}
        report = run(base, {**base, 'a.ts': 'export const x = "text";'})
        self.assertTrue(report['incomplete'])
        self.assertTrue(any('b.ts:2' in gap and 'boolean' in gap
                            for gap in report['analysis_gaps']), report)
