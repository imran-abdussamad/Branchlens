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

    def test_node20_self_export_and_private_subpath(self):
        files = {'package.json':json.dumps(dict(name='pkg', type='module',
                    exports={'.': {'types':'./dist/index.d.ts','default':'./dist/index.js'}})),
                 'tsconfig.json':json.dumps(dict(compilerOptions=dict(module='Node20', rootDir='src',
                     outDir='dist', declaration=True), include=['src'])),
                 'src/index.ts':'export function run(x:number) {}',
                 'src/private.ts':'export const secret = 1',
                 'test/client.ts':"import {run} from 'pkg'; run(1);"}
        report = run(files, {**files, 'src/index.ts':'export function run(x:string) {}'})
        self.assertFalse(report['incomplete'], report)
        self.assertEqual([f['line'] for f in report['findings']], [1])
        files['test/client.ts'] = "import {secret} from 'pkg/private';"
        self.assertTrue(run(files, files)['incomplete'])

    def test_no_guess_without_emit_mapping(self):
        files = {'tsconfig.json':'{"compilerOptions":{"module":"Node20","declaration":true}}',
                 'src/public.ts':'export const f = 1;',
                 'test/use.ts':"import {f} from '../dist/public.js';"}
        self.assertTrue(run(files, files)['incomplete'])


    def test_supplemental_test_diagnostics_are_advisory(self):
        before = {
            'tsconfig.json': json.dumps({
                'compilerOptions': {'strict': True},
                'include': ['src'],
            }),
            'src/api.ts': 'export function get(): {name: string} { return {name: "ok"}; }',
            'test/use.test.ts': "\n".join([
                "import {get} from '../src/api';",
                'const result = get();',
                *['result.name;' for _ in range(22)],
            ]),
        }
        after = {
            **before,
            'src/api.ts': 'export function get(): {name: string} | undefined { return {name: "ok"}; }',
        }
        report = run(before, after)
        self.assertFalse(report['incomplete'], report)
        self.assertEqual(report['analysis_gaps'], [])
        self.assertEqual(len(report['supplemental_diagnostics']), 22, report)
        self.assertTrue(all(
            item['path'] == 'test/use.test.ts'
            for item in report['supplemental_diagnostics']
        ), report)


    def test_compiler_mapped_javascript_output_is_not_unsupported(self):
        before = {
            'tsconfig.json': json.dumps({
                'compilerOptions': {'declaration': True, 'outDir': 'dist'},
                'include': ['source'],
            }),
            'source/index.ts': 'export function get(): string { return "ok"; }',
            'dist/index.js': 'exports.get = () => "ok";',
        }
        after = {
            **before,
            'source/index.ts': 'export function get(): number { return 1; }',
            'dist/index.js': 'exports.get = () => 1;',
        }
        report = run(before, after)
        self.assertFalse(any(
            gap == 'Unsupported changed source: dist/index.js'
            for gap in report['analysis_gaps']
        ), report)


    def test_javascript_test_consumer_is_indexed(self):
        files = {
            'package.json': json.dumps({
                'typings': 'dist/index.d.ts',
                'source': 'src/index.ts',
            }),
            'tsconfig.json': json.dumps({
                'compilerOptions': {
                    'declaration': True,
                    'module': 'commonjs',
                    'moduleResolution': 'node',
                    'noEmit': True,
                },
                'include': ['src'],
                'exclude': ['test'],
            }),
            'src/index.ts': (
                'export interface Emitter { on(): void; clear(): void; }\n'
                'export default function mitt(): Emitter { return {on() {}, clear() {}}; }'
            ),
            'test/index.js': "import mitt from '..'; const emitter = mitt(); emitter.clear();",
        }
        report = run(files, files)
        self.assertFalse(report['incomplete'], report)
        self.assertIn('test/index.js', report['tests'])
        self.assertTrue(any(
            item['from'] == 'test/index.js' and item['reason'] == 'package-source'
            for item in report['resolution_fallbacks']
        ), report)


    def test_scripted_test_typecheck_diagnostics_remain_gaps(self):
        before = {
            'package.json': json.dumps({
                'scripts': {'typecheck': 'tsc **/*.ts --noEmit'},
            }),
            'tsconfig.json': json.dumps({
                'compilerOptions': {'strict': True},
                'include': ['src'],
                'exclude': ['test'],
            }),
            'src/api.ts': 'export function get(): {name: string} { return {name: "ok"}; }',
            'test/use.test.ts': "import {get} from '../src/api'; const result = get(); result.name;",
        }
        after = {
            **before,
            'src/api.ts': 'export function get(): {name: string} | undefined { return {name: "ok"}; }',
        }
        report = run(before, after)
        self.assertTrue(report['incomplete'], report)
        self.assertTrue(any(
            gap.startswith('New compiler error without a call finding: test/use.test.ts:')
            for gap in report['analysis_gaps']
        ), report)
        self.assertEqual(report['supplemental_diagnostics'], [])


    def test_compiler_mapped_output_through_extended_config(self):
        before = {
            'node_modules/@sindresorhus/tsconfig/tsconfig.json': json.dumps({
                'compilerOptions': {'declaration': True, 'strict': True},
            }),
            'tsconfig.json': json.dumps({
                'extends': '@sindresorhus/tsconfig',
                'compilerOptions': {'outDir': 'dist'},
                'include': ['source'],
            }),
            'source/index.ts': 'export function get(): string { return "ok"; }',
            'dist/index.js': 'exports.get = () => "ok";',
        }
        after = {
            **before,
            'source/index.ts': 'export function get(): number { return 1; }',
            'dist/index.js': 'exports.get = () => 1;',
        }
        report = run(before, after)
        self.assertFalse(any(
            gap == 'Unsupported changed source: dist/index.js'
            for gap in report['analysis_gaps']
        ), report)


class GraphTests(unittest.TestCase):
    def test_npm_nested_cycle_and_hoisting(self):
        from locked_types import plan, url
        integrity = 'sha512-'+'A'*86+'=='
        manifest = {'dependencies': {'lib': '1', 'dep': '1'}}
        packages = {'': manifest}

        def package(path, version, **deps):
            pin = path.split('/')[-1], version+'.0.0', integrity
            packages['node_modules/'+path] = dict(version=pin[1], integrity=pin[2],
                                                   resolved=url(pin), dependencies=deps)

        package('lib', '1', dep='2')
        package('dep', '1')
        package('lib/node_modules/dep', '2', child='1')
        package('child', '1', lib='1')
        lock = json.dumps(dict(lockfileVersion=3, packages=packages))
        layout = plan(manifest, lock, None, set())
        self.assertEqual(layout.scope, 'full')
        self.assertEqual(len(layout), 4)
        self.assertEqual(layout.locations['dep', '2.0.0', integrity], ['node_modules/lib/node_modules/dep'])
        self.assertIn(('child', '1.0.0', integrity), layout)

    def test_pnpm_peer_variants_and_deep_cycle(self):
        from locked_types import plan
        integrity = 'sha512-'+'A'*86+'=='
        keys = ['lib@1.0.0', 'dep@1.0.0', 'dep@2.0.0', 'child@1.0.0']
        deps = {'lib': '1', 'dep': '1'}
        pins = {name: {'specifier': '1', 'version': '1.0.0'} for name in deps}
        lock = dict(lockfileVersion='9.0', importers={'.': {'dependencies': pins}},
                    packages={key: {'resolution': {'integrity': integrity}} for key in keys},
                    snapshots={'lib@1.0.0': {'dependencies': {'dep': '2.0.0(lib@1.0.0)'}},
                               'dep@1.0.0': {},
                               'dep@2.0.0(lib@1.0.0)': {'dependencies': {'child': '1.0.0'}},
                               'child@1.0.0': {'dependencies': {'lib': '1.0.0'}}})
        layout = plan({'dependencies': deps}, None, json.dumps(lock), set())
        self.assertEqual(len(layout), 4)
        self.assertEqual(layout.locations['child', '1.0.0', integrity],
                         ['node_modules/lib/node_modules/dep/node_modules/child'])

    def test_lock_bound_approval(self):
        import tempfile
        from pathlib import Path
        from trusted_snapshot import build, read
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'node_modules/lib').mkdir(parents=True)
            (root/'node_modules/lib/index.d.ts').write_text('export declare const f: string;')
            manifest = root/'package.json'
            manifest.write_text('{}')
            lock = root/'package-lock.json'
            lock.write_text('{"lockfileVersion":3}')
            build(manifest, root, root/'approved')
            self.assertTrue(read(root/'approved', b'{}', (lock.name, lock.read_bytes()))[1])
            for other in (None, (lock.name, b'{}')):
                with self.assertRaises(ValueError):
                    read(root/'approved', b'{}', other)


    def test_pnpm_missing_platform_optional_dependency(self):
        from locked_types import plan
        integrity = 'sha512-'+'A'*86+'=='
        lock = dict(
            lockfileVersion='9.0',
            importers={'.': {'dependencies': {
                'lib': {'specifier': '1', 'version': '1.0.0'}
            }}},
            packages={'lib@1.0.0': {'resolution': {'integrity': integrity}}},
            snapshots={'lib@1.0.0': {
                'optionalDependencies': {'native-addon': '1.0.0'}
            }},
        )
        layout = plan({'dependencies': {'lib': '1'}}, None, json.dumps(lock), set())
        self.assertEqual(list(layout), [('lib', '1.0.0', integrity)])
        self.assertEqual(layout.scope, 'full')
        with self.assertRaisesRegex(ValueError, 'Imported optional dependency'):
            plan({'dependencies': {'lib': '1'}}, None, json.dumps(lock), {'native-addon'})

class ScoreTests(unittest.TestCase):
    def test_incomplete_threshold_and_recall(self):
        from evaluate_accuracy import coverage_evidence
        stats = dict(tp=0, fn=3, cases=10, abstentions=1)
        result = coverage_evidence(stats)
        self.assertFalse(result['coverage_gate_passed'])
        self.assertEqual(result['labelled_positives'], 3)
        self.assertEqual(result['recall_wilson_95'][0], 0)
        self.assertTrue(coverage_evidence(dict(stats, cases=11))['coverage_gate_passed'])
        self.assertIsNone(coverage_evidence(dict(stats, fn=0))['recall_wilson_95'])

    def test_holdout_is_disjoint(self):
        from pathlib import Path
        root = Path(__file__).parent/'evaluation'/'review'
        import hashlib
        data = (root/'candidates.json').read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(),
                         '58536089882157c166afe35fd0efae43632cceda11e1f7103b4799ca03292905')
        rows = json.loads(data)
        held = [r for r in rows if r['split'] == 'holdout']
        dev = [r for r in rows if r['split'] == 'development']
        self.assertEqual((len(held), len(dev)), (16, 32))
        self.assertFalse({r['repo'] for r in held} & {r['repo'] for r in dev})
        self.assertEqual(len({r[k] for r in rows for k in ('base','head')}), 2*len(rows))
        self.assertTrue(all(c in dev for c in json.loads((root/'development.json').read_text())))

    def test_missed_site_counts_on_failed_scan(self):
        from unittest.mock import patch
        from evaluate_accuracy import evaluate
        case = dict(repo='.', base='a'*40, head='b'*40,
                    expected=[dict(path='x.ts', line=2, rule='Call compatibility')])
        with patch('evaluate_accuracy.revision', side_effect=lambda repo, ref: ref), \
                patch('evaluate_accuracy.analyze_core', side_effect=TimeoutError):
            report = evaluate([case])
        self.assertEqual(report['recall'], 0)
        self.assertEqual(report['fn'], 1)
        self.assertFalse(report['coverage_gate_passed'])

    def test_recorded_coverage_and_recall(self):
        from pathlib import Path
        from evaluate_accuracy import coverage_evidence
        root = Path(__file__).parent/'evaluation'
        for name in ('review/results.json', 'tsc/reliability-results.json'):
            result = json.loads((root/name).read_text())
            rows = result['results']
            self.assertEqual(result['cases'], len(rows))
            self.assertEqual(result['abstentions'], sum(row['incomplete'] for row in rows))
            for field in ('tp', 'fp', 'fn'):
                self.assertEqual(result[field], sum(len(r[field]) for r in rows if r['scored']))
            self.assertEqual(result['coverage_gate_passed'], coverage_evidence(result)['coverage_gate_passed'])
            positives = result['tp'] + result['fn']
            self.assertEqual(result['recall'], result['tp']/positives if positives else None)
