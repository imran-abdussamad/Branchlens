import json
import unittest
from test_core_projects import run


class CompilerTests(unittest.TestCase):
    def test_node20_generated_relative_output(self):
        config = dict(compilerOptions=dict(module='Node20', declaration=True, rootDir='src',
                                          outDir='dist'), include=['src'])
        before = {'tsconfig.json': json.dumps(config),
                  'src/public.ts':'export function f(n: number) {}',
                  'test/use.ts':"import {f} from '../dist/public.js'; f(1);"}
        report = run(before, {**before, 'src/public.ts':'export function f(n: string) {}'})
        self.assertEqual(report['compiler'], '5.9.3')
        self.assertFalse(report['incomplete'], report)
        self.assertEqual([r['path'] for r in report['findings']], ['test/use.ts'])
        self.assertEqual(report['resolution_fallbacks'][0]['reason'], 'declaration-source')

    def test_no_guess_without_emit_mapping(self):
        files = {'tsconfig.json':'{"compilerOptions":{"module":"Node20","declaration":true}}',
                 'src/public.ts':'export const f = 1;',
                 'test/use.ts':"import {f} from '../dist/public.js';"}
        self.assertTrue(run(files, files)['incomplete'])
