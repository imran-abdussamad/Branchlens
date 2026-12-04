"""Build a bounded matrix or execute exactly one selected test file."""
import json
import os
from pathlib import Path
import re
import tempfile
import xml.etree.ElementTree as ET
import subprocess
import sys

def plan(report):
    tests=sorted(set(report['tests']))
    return dict(include=[dict(id=i+1,path=p) for i,p in enumerate(tests[:50])]),len(tests)

def execute(repo,path,output):
    repo=repo.resolve()
    target=(repo/path).resolve(strict=True)
    target.relative_to(repo)
    if not target.is_file():raise ValueError('Expected a test file')
    if target.suffix=='.py':
        runner='pytest'
        cmd=[sys.executable,'-m','pytest','-q','--junitxml',str(output),'--',str(target)];cwd=repo
    else:
        cwd=next((d for d in [target.parent,*target.parent.parents] if d.is_relative_to(repo) and (d/'package.json').is_file()),repo)
        pkg=json.loads((cwd/'package.json').read_text()) if (cwd/'package.json').exists() else {}
        deps={**pkg.get('dependencies',{}),**pkg.get('devDependencies',{})}
        runner=os.getenv('BRANCHLENS_JS_RUNNER') or next((r for r in ('vitest','jest') if r in deps),'node')
        if runner=='node':cmd=['node','--test','--test-reporter=tap',str(target)]
        elif runner in ('vitest','jest'):
            exe=next((d/'node_modules'/'.bin'/runner for d in [cwd,*cwd.parents] if d.is_relative_to(repo) and (d/'node_modules'/'.bin'/runner).is_file()),None)
            if not exe:raise RuntimeError('Test runner missing; configure the trusted setup script')
            if runner=='vitest':
                args=['run','--reporter=json','--outputFile='+str(output),str(target.relative_to(cwd))]
            else:args=['--json','--outputFile='+str(output),'--runInBand','--runTestsByPath',str(target)]
            cmd=[str(exe),*args]
        else:raise ValueError('Unsupported JS test runner')
    if runner=='node':
        with output.open('wb') as out:
            status=subprocess.run(cmd,cwd=cwd,timeout=1200,stdout=out).returncode
        tap=output.read_text(errors='replace')
        print(tap[-16000:])
    else:
        status=subprocess.run(cmd,cwd=cwd,timeout=1200).returncode
    if status:
        return 3 if runner=='pytest' and status==5 else 1
    if runner=='pytest':
        cases=ET.parse(output).findall('.//testcase')
        skipped=sum(c.find('skipped') is not None for c in cases)
        passed=len(cases)-skipped
    elif runner=='node':
        def count(key):
            matches=re.findall(r'^# '+key+r' (\d+)\s*$',tap,re.M)
            return int(matches[-1]) if matches else 0
        passed=count('pass');skipped=count('skipped')+count('todo')
    else:
        data=json.loads(output.read_text())
        passed=data.get('numPassedTests',0)
        skipped=data.get('numPendingTests',0)+data.get('numTodoTests',0)
    if not passed:return 3
    return 4 if skipped else 0


def run(repo,path):
    with tempfile.TemporaryDirectory() as tmp:
        return execute(repo,path,Path(tmp)/'results')


if __name__=='__main__':
    if sys.argv[1]=='plan':
        matrix,count=plan(json.load(sys.stdin))
        with open(os.environ['GITHUB_OUTPUT'],'a') as out:
            print('matrix='+json.dumps(matrix,separators=(',',':')),file=out)
            print('count='+str(count),file=out)
    else:sys.exit(run(Path(sys.argv[2]),os.environ['SELECTED_TEST']))
