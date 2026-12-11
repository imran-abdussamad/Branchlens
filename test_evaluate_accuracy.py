import unittest

from evaluate_accuracy import passes_precision_gate, wilson_interval


class AccuracyMetricTests(unittest.TestCase):
    def test_wilson_interval_is_bounded_and_contains_point_estimate(self):
        low, high = wilson_interval(95, 100)
        self.assertGreaterEqual(low, 0)
        self.assertLessEqual(high, 1)
        self.assertLess(low, 0.95)
        self.assertGreater(high, 0.95)

    def test_wilson_interval_is_undefined_without_observations(self):
        self.assertIsNone(wilson_interval(0, 0))

    def test_wilson_interval_handles_all_successes_without_claiming_certainty(self):
        low, high = wilson_interval(20, 20)
        self.assertLess(low, 1)
        self.assertEqual(high, 1)

    def test_invalid_binomial_counts_are_rejected(self):
        for successes, total in ((-1, 5), (6, 5), (1.5, 5), (1, -1)):
            with self.subTest(successes=successes, total=total):
                with self.assertRaises(ValueError):
                    wilson_interval(successes, total)

    def test_precision_gate_uses_exact_counts_not_rounded_percentage(self):
        self.assertTrue(passes_precision_gate({"tp": 91, "fp": 9}))
        self.assertFalse(passes_precision_gate({"tp": 90, "fp": 10}))
        self.assertFalse(passes_precision_gate({"tp": 0, "fp": 0}))


if __name__ == "__main__":
    unittest.main()
