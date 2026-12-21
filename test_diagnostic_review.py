import unittest
from test_core_projects import run
from risk_gate import describe, evaluate
from gitlab import gate, render


class DiagnosticReview(unittest.TestCase):
    def test_explicit_generic_and_unused_expectation(self):
        base = {'api.ts': 'export function send<T>(x:T){}',
                'test/use.ts': """import {send} from '../api';
// @ts-expect-error
send<string>(1);
send<boolean>(true);
"""}
        report = run(base, {**base, 'api.ts': 'export function send<K extends string>(x:any){}'})
        self.assertFalse(report['incomplete'], report)
        self.assertEqual([(d['code'], d['line']) for d in report['findings']], [(2344, 4)])
        self.assertEqual([(d['code'], d['line']) for d in report['compiler_diagnostics']], [(2578, 2)])

    def test_changed_type_argument_is_not_an_existing_call_break(self):
        base = {'a.ts': 'function f<T extends number>(){}\nf<1>();'}
        report = run(base, {'a.ts': base['a.ts'].replace('f<1>', 'f<string>')})
        self.assertTrue(report['incomplete'])
        self.assertFalse(report['findings'])

    def test_return_error_requires_review_without_caller_prediction(self):
        report = run({'a.ts': 'function f<T>(x:any):T {return x;}'},
                     {'a.ts': 'function f<T>(x:number):T {return x;}'})
        self.assertEqual(report['decision'], 'review')
        self.assertFalse(report['incomplete'])
        self.assertFalse(report['findings'])
        self.assertEqual(report['compiler_diagnostics'][0]['kind'], 'return_type')
        for summary in (describe(report), render(report)):
            self.assertIn('TS2322', summary)
        for strict in (False, True):
            config = {'risk_gate': {'mode': 'enforce', 'block_incomplete': strict}}
            result = evaluate({'caller_review': report}, config)
            self.assertEqual(result['recommendation'], 'review')
            self.assertEqual(result['conclusion'], 'failure' if strict else 'neutral')
            self.assertEqual(gate(report, config), strict)

    def test_added_argument_and_existing_caller_are_distinct(self):
        base = {'api.ts': 'export function send(x:{body:string}){}',
                'test/use.ts': "import {send} from '../api';\nsend({body:'ok'});\n"}
        head = {**base, 'test/use.ts': base['test/use.ts'] + 'send({body:false});\n'}
        report = run(base, head)
        self.assertEqual(report['decision'], 'review')
        self.assertFalse(report['incomplete'], report)
        self.assertEqual(report['findings'], [])
        self.assertEqual(report['compiler_diagnostics'][0]['kind'], 'added_test_argument')
        report = run(base, {**base, 'api.ts': 'export function send(x:{body:number}){}'})
        self.assertEqual(report['findings'][0]['line'], 2)
        self.assertFalse(report['compiler_diagnostics'])
