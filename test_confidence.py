import unittest
from guidance import confidence

class ConfidenceTests(unittest.TestCase):
    def test_tiers(self):
        for rule in ('API compatibility','Route contract','Public interface'):
            self.assertEqual(confidence({'rule':rule}), 'Evidence')
        for rule in ('Call compatibility','Test coverage review','Dynamic execution','Shared module','Migration review'):
            self.assertEqual(confidence({'rule':rule}), 'Heuristic')
        self.assertEqual(confidence({'rule':'Migration impact','message':'Destructive SQL detected.'}), 'Evidence')
        self.assertEqual(confidence({'rule':'Migration impact','message':'Application source references schema object x'}), 'Heuristic')
