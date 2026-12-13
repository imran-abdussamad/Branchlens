"""Exercise real checker bindings, including missing and invalid fallback targets."""
import json
import unittest
from test_core_projects import run


class ImportResolution(unittest.TestCase):
    def test_implicit_classic_uses_installed_declarations_and_directory(self):
        before = {
            'tsconfig.json': '{"compilerOptions":{"module":"ESNext","target":"ESNext"}}',
            'test/fixtures/index.ts': 'export function f(x:number){}',
            'test/use.ts': "import {test} from 'lib'; import {f} from './fixtures/'; test(); f(1);",
            'node_modules/lib/package.json': '{"types":"types/index.d.ts"}',
            'node_modules/lib/types/index.d.ts': 'export declare function test(): void;',
        }
        after = dict(before, **{'test/fixtures/index.ts':'export function f(x:string){}'})
        result = run(before, after)
        self.assertEqual(result['analysis_gaps'], [])
        self.assertEqual([f['path'] for f in result['findings']], ['test/use.ts'])
        self.assertEqual({r['specifier'] for r in result['resolution_fallbacks']}, {'lib','./fixtures/'})

    def test_explicit_classic_and_missing_external_stay_unresolved(self):
        for config in ('"moduleResolution":"classic",',''):
            files = {'tsconfig.json':'{"compilerOptions":{'+config+'"module":"ESNext"}}',
                     'use.ts':"import {x} from 'missing'; x();"}
            if config:
                files['node_modules/missing/index.d.ts']='export declare function x(): void;'
            self.assertTrue(run(files,files)['incomplete'])

    def package(self, **fields):
        return {'tsconfig.json':'{"compilerOptions":{"moduleResolution":"node"},"exclude":["test"]}',
                'pkg/package.json':json.dumps(dict({'typings':'dist/index.d.ts','source':'src/main.ts'},**fields)),
                'pkg/src/main.ts':'export function send(x:number){}',
                'pkg/test/use.ts':"import {send} from '..'; send(1);"}

    def test_declared_package_source_resolves_a_real_caller(self):
        before=self.package()
        after=dict(before, **{'pkg/src/main.ts':'export function send(x:string){}'})
        report=run(before,after)
        self.assertEqual(report['analysis_gaps'],[])
        self.assertEqual([f['path'] for f in report['findings']],['pkg/test/use.ts'])
        self.assertEqual(report['resolution_fallbacks'][0]['target'],'pkg/src/main.ts')

    def test_existing_declarations_win(self):
        files=self.package()
        files['pkg/dist/index.d.ts']='export declare function send(x:number):void;'
        report=run(files,dict(files, **{'pkg/src/main.ts':'export function send(x:string){}'}))
        self.assertFalse(report['findings'])
        self.assertFalse(report.get('resolution_fallbacks'))

    def test_never_guess_sources_or_bypass_exports(self):
        for fields in ({'source':'../other.ts'},{'source':None},{'exports':{'.':'./dist/index.js'}}):
            files=self.package(**fields)
            files['other.ts']='export function send(x:number){}'
            self.assertTrue(run(files,files)['incomplete'])
