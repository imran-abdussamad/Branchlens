import unittest
from reference_selection import select


class SelectionTests(unittest.TestCase):
    def test_rank_and_exclude(self):
        edges={'price.ts':[(p,2,'likely reference to formatPrice') for p in ['a.test.ts','b.test.ts','c.test.ts','z.test.ts','fixtures/x.test.ts']]+[('other.test.ts',1,'imports')]}
        rows=select({'price.ts':['formatPrice','other']},{},edges,{'z.test.ts'})
        self.assertEqual([t['path'] for t in rows[0]['tests']],['z.test.ts','a.test.ts','b.test.ts'])
        self.assertEqual(rows[1]['status'],'no_reference')
