import unittest
from test_selection import select
from preflight import compact
class PreflightTests(unittest.TestCase):
    def test_rank_and_exclude(self):
        edges={'price.ts':[(p,2,'likely reference to formatPrice') for p in ['a.test.ts','b.test.ts','c.test.ts','z.test.ts','fixtures/x.test.ts']]+[('other.test.ts',1,'imports')]}
        rows=select({'price.ts':['formatPrice','other']},{},edges,{'z.test.ts'})
        self.assertEqual([t['path'] for t in rows[0]['tests']],['z.test.ts','a.test.ts','b.test.ts'])
        self.assertEqual(rows[1]['status'],'no_reference')
    def test_compact(self):
        r=dict(base='a',head='b',risk_gate=dict(recommendation='review',incomplete=False,uncovered_paths=[]),skipped=[],findings=[],test_coverage=[dict(status='no_reference')],tests=[],downstream={'large':'graph'})
        result=compact(r)
        self.assertNotIn('downstream',result)
        self.assertIn('Add or identify tests for symbols with no_reference',result['next_actions'])
