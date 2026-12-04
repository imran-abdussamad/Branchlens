import unittest
from risk_gate import evaluate,policy

class RiskGateTests(unittest.TestCase):
    def report(self):
        return dict(findings=[dict(rule='API compatibility',path='openapi.yaml',line=1,revision='abc',message='Type changed'),dict(rule='Migration impact',path='migration.sql',line=1,revision='abc',message='Destructive SQL detected.')],analyzed_paths=['app.go'],changed_paths=['app.go'])
    def test_advisory_and_enforce(self):
        r=self.report();g=evaluate(r)
        self.assertEqual((g['score'],g['conclusion'],g['blocked']),(100,'neutral',False))
        self.assertEqual(evaluate(r,{'risk_gate':{'mode':'enforce'}})['conclusion'],'failure')
    def test_incomplete(self):
        r=self.report();r['findings']=[];r['changed_paths'].append('unknown.txt')
        self.assertEqual(evaluate(r)['conclusion'],'neutral')
        self.assertTrue(evaluate(r,{'risk_gate':{'mode':'enforce','block_incomplete':True}})['blocked'])
    def test_dedup_and_policy(self):
        r=self.report();r['findings']=[r['findings'][0]]*3
        self.assertEqual(evaluate(r)['score'],45)
        with self.assertRaises(ValueError):policy({'threshold':True})
    def test_clean(self):
        r=self.report();r['findings']=[]
        self.assertEqual(evaluate(r)['conclusion'],'success')
