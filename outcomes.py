"""Conservative follow-up edits at previously flagged head call sites."""
import re
from review import git

def measure(repo, previous, head):
    old=previous['head']
    if old==head:return []
    import subprocess
    if subprocess.run(['git','-C',str(repo),'merge-base','--is-ancestor',old,head],stdout=subprocess.DEVNULL).returncode:return []
    results=[]
    for f in previous['sites']:
        path=f['path']; line=f['line']
        diff=git(repo,'diff','--no-ext-diff','--no-textconv','--no-renames','--unified=0',old,head,'--',':(literal)'+path).decode(errors='replace')
        for m in re.finditer(r'^@@ -(\d+)(?:,(\d+))? \+\d+(?:,\d+)? @@',diff,re.M):
            start=int(m[1]); count=int(m[2]) if m[2] is not None else 1
            if start<=line<start+count:
                results.append(f);break
    return results

def sites(report):
    return [dict(path=p,line=n) for p,n in sorted({(f['path'],f['line']) for f in report['findings'] if f['rule']=='Call compatibility' and f['revision']==report['head'] and isinstance(f['line'],int) and f['line']>0})]
