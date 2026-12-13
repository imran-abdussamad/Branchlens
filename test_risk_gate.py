import unittest
from risk_gate import evaluate, policy


class RiskGateTests(unittest.TestCase):
    def check(self, findings=None, gaps=None, **rules):
        core = dict(findings=findings or [], analysis_gaps=gaps or [],
                    incomplete=False, decision='no_detected_breakage')
        report = dict(caller_review=core, skipped=['unknown'], unresolved=['dynamic'],
                      findings=[dict(rule=rule) for rule in
                                ('Migration review', 'Public interface', 'Shared module', 'Call compatibility')])
        return evaluate(report, {'risk_gate': rules})

    def test_legacy_cannot_block_or_downgrade(self):
        self.assertEqual(self.check(mode='enforce', threshold=1, block_incomplete=True)['conclusion'], 'success')

    def test_all_compiler_findings(self):
        for rule in ('Call compatibility', 'Removed symbol reference'):
            self.assertEqual(self.check([dict(rule=rule)])['conclusion'], 'neutral')
            self.assertEqual(self.check([dict(rule=rule)], mode='enforce', threshold=100)['conclusion'], 'failure')

    def test_gap_prevents_success(self):
        self.assertEqual(self.check(gaps=['limit'])['conclusion'], 'neutral')
        self.assertTrue(self.check(gaps=['limit'], mode='enforce', block_incomplete=True)['blocked'])

    def test_outside_scope(self):
        self.assertEqual(evaluate({'findings': []})['conclusion'], 'neutral')
        with self.assertRaises(ValueError):
            policy({'threshold': True})
