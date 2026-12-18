"""Guard the boundary between real GitHub PRs and constructed client comparisons."""
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).parent/'evaluation'/'tsc'/'api'


class ApiEvidenceTests(unittest.TestCase):
    def test_separate_evidence(self):
        labels = json.loads((ROOT/'labels.json').read_text())
        sample = json.loads((ROOT/'sample.json').read_text())
        results = json.loads((ROOT/'results.json').read_text())
        self.assertEqual(len({c['pr'] for c in sample}), len(sample))
        for arm in ('original', 'frozen'):
            stats = results[arm]
            self.assertEqual(stats['cases'], len(sample))
            self.assertEqual(stats['abstentions'], sum(row['incomplete'] for row in stats['results']))
            for case, label, row in zip(sample, labels[arm], stats['results'], strict=True):
                self.assertEqual(case['pr'], row['pr'])
                self.assertEqual(case['pr'], label['pr'])
                self.assertEqual(case['base'], label['base'])
                self.assertEqual(case['head'] == label['head'], arm == 'original')
                if row['scored']:
                    expected = sorted([s['path'], s['line'], s['rule']] for s in label['expected'])
                    self.assertEqual(expected, sorted(row['tp']+row['fn']))
            for k in ('tp', 'fp', 'fn'):
                self.assertEqual(stats[k], sum(len(r.get(k, [])) for r in stats['results']))
        self.assertFalse(results['frozen']['release_eligible'])
        self.assertNotIn('precision_gate_passed', results['frozen'])
        self.assertNotIn('precision_wilson_95', results['frozen'])
