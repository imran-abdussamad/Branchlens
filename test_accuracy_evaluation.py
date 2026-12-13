import unittest
from unittest.mock import patch
from evaluate_accuracy import evaluate, passes_precision_gate, wilson_interval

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
        self.assertAlmostEqual(result['abstention_rate'], 1/3)
        self.assertEqual(result['labelled_predictions'], 2)
        self.assertAlmostEqual(result['recall'],1/3)

    def test_release_precision_boundary(self):
        for tp, fp, expected in ((0, 0, False), (9, 1, False), (2, 0, False), (10, 1, False), (19, 0, False),
                                 (20, 0, False), (34, 0, False), (35, 0, True),
                                 (95, 5, False), (96, 4, True)):
            with self.subTest(tp=tp, fp=fp):
                self.assertEqual(passes_precision_gate(dict(tp=tp, fp=fp)), expected)

    def test_wilson_interval(self):
        self.assertIsNone(wilson_interval(0, 0))
        low, high = wilson_interval(2, 2)
        self.assertAlmostEqual(low, 0.3423802275)
        self.assertEqual(high, 1)
        low, high = wilson_interval(0, 20)
        self.assertEqual(low, 0)
        self.assertAlmostEqual(high, 0.161125158)
        with self.assertRaises(ValueError):
            wilson_interval(2, 1)

    def test_minimum_is_enforced_even_with_high_bound(self):
        with patch('evaluate_accuracy.wilson_interval', return_value=(0.95, 1.0)):
            self.assertFalse(passes_precision_gate(dict(tp=19, fp=0)))
            self.assertTrue(passes_precision_gate(dict(tp=20, fp=0)))

    def test_failed_scan_counts_as_abstention(self):
        case = dict(repo='.', base='a'*40, head='b'*40, expected=[])
        with patch('evaluate_accuracy.revision', side_effect=lambda repo, ref: ref), \
                patch('evaluate_accuracy.analyze_core', side_effect=TimeoutError):
            result = evaluate([case])
        self.assertEqual(result['abstention_rate'], 1)
        self.assertIsNone(result['precision_wilson_95'])
        self.assertFalse(result['precision_gate_passed'])
