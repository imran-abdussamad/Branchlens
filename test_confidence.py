import unittest
from guidance import confidence
from risk_gate import evaluate

class ConfidenceTests(unittest.TestCase):
    def test_tiers(self):
        for rule in ('API compatibility','Route contract','Public interface'):
            self.assertEqual(confidence({'rule':rule}), 'Evidence')
        for rule in ('Call compatibility','Test coverage review','Dynamic execution','Shared module','Migration review'):
            self.assertEqual(confidence({'rule':rule}), 'Heuristic')
        self.assertEqual(confidence({'rule':'Migration impact','message':'Destructive SQL detected.'}), 'Evidence')
        self.assertEqual(confidence({'rule':'Migration impact','message':'Application source references schema object x'}), 'Heuristic')
    def test_legacy_sensitive_path_has_no_weight(self):
        report={'findings':[{'rule':'Sensitive path','path':p} for p in ('author.py','test_auth.py','auth.py')], 'analyzed_paths':['auth.py']}
        self.assertEqual(evaluate(report)['score'],0)
