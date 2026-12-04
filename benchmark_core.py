"""Small synthetic smoke benchmark; not a release-validation corpus."""
import json,subprocess
from pathlib import Path
cases=[('type narrowing','string','number',"f('x')",True),('unchanged','string','string',"f('x')",False),('widening','string','string | number',"f('x')",False),('preexisting error','number','boolean',"f('x')",False),('alias','string','number',"g('x')",True),('shadow','string','number',"{ const f=(x:string)=>x; f('x'); }",False)]
tp=fp=fn=0
for name,b,h,call,expected in cases:
    consumer="import {f"+(' as g' if name=='alias' else '')+"} from './a'; "+call
    data=dict(base={'a.ts':f'export function f(x:{b}){{}}','b.ts':consumer},head={'a.ts':f'export function f(x:{h}){{}}','b.ts':consumer},changed=['a.ts'],gaps=[],base_sha='base',head_sha='head')
    report=json.loads(subprocess.check_output(['node',str(Path(__file__).with_name('symbol_core.cjs'))],input=json.dumps(data).encode()))
    count=len(report['findings']); tp+=int(expected and count>0); fp+=max(0,count-int(expected)); fn+=int(expected and not count)
    print(name, count, 'expected',int(expected))
print(json.dumps(dict(tp=tp,fp=fp,fn=fn,precision=tp/(tp+fp) if tp+fp else None,recall=tp/(tp+fn) if tp+fn else None)))
assert fp==fn==0
