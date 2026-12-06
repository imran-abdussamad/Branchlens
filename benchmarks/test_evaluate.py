import unittest
from benchmarks.evaluate import evaluate


def row(line):
    return dict(path="b.ts", line=line, code=2345, symbol="f")


class EvaluateTests(unittest.TestCase):
    def test_exact_site_metrics_and_incomplete(self):
        case = dict(id="example", status="reviewed", base="a", head="b",
                    expected=[row(1), row(2)],
                    report=dict(base="a", head="b", findings=[row(1), row(3)],
                                incomplete=True, analysis_gaps=["missing module"]))
        result = evaluate([case, dict(id="pending", status="candidate")])
        self.assertEqual((result["tp"], result["fp"], result["fn"]), (1, 1, 1))
        self.assertEqual((result["precision"], result["recall"]), (0.5, 0.5))
        self.assertEqual((result["incomplete"], result["unscored"]), (1, 1))

    def test_empty_corpus_is_not_perfect_accuracy(self):
        result = evaluate([])
        self.assertIsNone(result["precision"])
        self.assertIsNone(result["recall"])

    def test_revision_mismatch_is_rejected(self):
        case = dict(id="wrong", status="reviewed", base="a", head="b",
                    report=dict(base="a", head="c"))
        with self.assertRaises(ValueError):
            evaluate([case])
