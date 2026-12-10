import unittest
from unittest.mock import patch
from evaluate_accuracy import evaluate, passes_precision_gate

class AccuracyEvaluation(unittest.TestCase):
    def test_metrics_and_abstentions(self):
        sha='a'*40
        other='b'*40
        expected=[dict(path='caller.ts',line=2,rule='Call compatibility')]
        cases=[dict(repo='.',base=sha,head=other,expected=expected)]*3
        reports=[
            dict(findings=expected, incomplete=False, analysis_gaps=[]),
            dict(findings=[dict(path='caller.ts',line=3,rule='Call compatibility')],incomplete=False,analysis_gaps=[]),
            dict(findings=[],incomplete=True,analysis_gaps=['missing declaration']),
        ]
        with patch('evaluate_accuracy.revision',side_effect=lambda repo,ref:ref), patch('evaluate_accuracy.analyze_core',side_effect=reports):
            result=evaluate(cases)
        self.assertEqual((result['tp'],result['fp'],result['fn'],result['abstentions']),(1,1,2,1))
        self.assertEqual(result['precision'],0.5)
        self.assertAlmostEqual(result['recall'],1/3)

    def test_release_precision_boundary(self):
        for tp, fp, expected in ((0, 0, False), (9, 1, False), (10, 1, True)):
            with self.subTest(tp=tp, fp=fp):
                self.assertEqual(passes_precision_gate(dict(tp=tp, fp=fp)), expected)
