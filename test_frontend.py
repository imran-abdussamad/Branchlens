import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from demo import sample, seed
from engine import analyze
from store import init, connect, DEFAULT
from review import git


class FrontendImpact(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        init(self.root)
        self.db=connect(self.root)
        self.addCleanup(self.db.close)
        self.repo=self.root/'frontend'
        self.repo.mkdir()
        self.base,self.head=sample(self.repo,frontend=True)

    def report(self,base=None,head=None):
        return analyze(self.repo, base or self.base, head or self.head, DEFAULT,self.db)

    def test_component_chain_and_warm_cache(self):
        report=self.report()
        test='src/PriceTag.test.tsx'
        self.assertEqual(report['tests'],[])
        self.assertEqual(report['test_coverage'][0]['status'],'no_reference')
        self.assertEqual(report['downstream'][test],[[test,3,'likely reference to default','src/PriceTag.tsx'],['src/PriceTag.tsx',2,'likely reference to formatPrice','src/price.ts']])
        self.assertIn('Public interface',[f['rule'] for f in report['findings']])
        self.assertIn('Call compatibility',[f['rule'] for f in report['findings']])
        self.assertEqual(report['symbols']['src/price.ts'],['formatPrice'])
        from unittest.mock import Mock
        import frontend
        with patch.object(frontend,'subprocess',Mock(spec=[])):
            self.assertEqual(self.report(),report)

    def test_module_forms_and_unrelated_text(self):
        samples={
            'src/barrel/index.ts':"export { formatPrice } from '../price';",
            'src/entry.mjs':"import {formatPrice} from './barrel';",
            'src/lazy.js':"const later = () => import('./price.js');",
            'src/legacy.cjs':"module.exports = require('./price');",
            'src/other.ts':"""// import './price'
const note = "require('./price')";
import external from 'price';""",
            'src/bad.ts':'export function ('
        }
        for key,data in samples.items():
            path=self.repo/key
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(data)
        git(self.repo,'add','.')
        git(self.repo,'commit','-qm','Consumers')
        start=git(self.repo,'rev-parse','HEAD').decode().strip()
        (self.repo/'src/price.ts').unlink()
        git(self.repo,'commit','-qam','Delete pricing module')
        result=self.report(start,git(self.repo,'rev-parse','HEAD').decode().strip())
        self.assertEqual(result['changes']['src/price.ts']['status'],'deleted')
        self.assertIn('src/entry.mjs',result['historical'])
        self.assertIn('src/lazy.js',result['historical'])
        self.assertIn('src/legacy.cjs',result['historical'])
        self.assertNotIn('src/other.ts',result['historical'])
        self.assertIn('src/bad.ts',result['skipped'])

    def test_demo_upgrade_is_idempotent(self):
        seed(self.root)
        seed(self.root)
        self.assertEqual([r[0] for r in self.db.execute('select num from reports order by num')],[18,19,20])
