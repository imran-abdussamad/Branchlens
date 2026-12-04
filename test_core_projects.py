import unittest,json,subprocess
from pathlib import Path

def run(base,head):
    return json.loads(subprocess.check_output(['node',str(Path(__file__).with_name('symbol_core.cjs'))],input=json.dumps(dict(base=base,head=head,changed=list(head),gaps=[],base_sha='base',head_sha='head')).encode()))
class CoreProjects(unittest.TestCase):
    def test_removed(self):
        b={'a.ts':'export function f() {}','b.ts':"import {f} from './a'; f();"}
        r=run(b,{**b,'a.ts':'export function g() {}'})
        self.assertTrue(any(f['symbol']=='f' and f['rule']=='Removed symbol reference' for f in r['findings']),r)
    def test_safe_rename(self):
        b={'a.ts':'export function f() {}','b.ts':"import {f} from './a'; f();"}
        self.assertFalse(run(b,{'a.ts':'export function g() {}','b.ts':"import {g} from './a'; g();"})['findings'])
    def test_monorepo(self):
        b={'tsconfig.json':'{"files":[],"references":[{"path":"./packages/a"}]}','packages/a/tsconfig.json':'{"include":["src/**/*.ts"],"compilerOptions":{"strict":true}}','packages/a/src/a.ts':'export function f(x:string) {}','packages/a/src/b.ts':"import {f} from './a'; f('x');",'packages/b/tsconfig.build.json':'{"include":["*.ts"]}','packages/b/a.ts':'export function h(x:string) {}','packages/b/b.ts':"import {h} from './a'; h('x');"}
        r=run(b,{**b,'packages/a/src/a.ts':'export function f(x:number) {}','packages/b/a.ts':'export function h(x:number) {}'})
        self.assertEqual({f['symbol'] for f in r['findings']},{'f','h'},r)
if __name__=='__main__': unittest.main()
