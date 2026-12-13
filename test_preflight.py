import unittest
from preflight import compact
class PreflightTests(unittest.TestCase):
    def test_compact(self):
        r=dict(base='a',head='b',risk_gate=dict(recommendation='review',incomplete=False,uncovered_paths=[]),skipped=[],findings=[],test_coverage=[dict(status='no_reference')],tests=[],downstream={'large':'graph'})
        result=compact(r)
        self.assertNotIn('downstream',result)
        self.assertIn('Add or identify tests for symbols with no_reference',result['next_actions'])
