"""Rank symbol-level static test references, not module reachability."""
from pathlib import PurePosixPath as Path
import frontend


def is_test(path):
    parts=Path(path.lower()).parts
    if any(p in {'fixtures','fixture','__fixtures__','__mocks__','mocks','testdata','snapshots','__snapshots__'} for p in parts[:-1]): return False
    name=parts[-1]
    if name.startswith(('fixture','conftest.')) or '.fixture.' in name or name.endswith('_fixture.py'): return False
    return frontend.is_test(path) or path.endswith(('_test.go','_test.py')) or path.endswith('.py') and name.startswith('test_')


def select(symbols, files, edges, changed):
    rows=[]
    for path,names in sorted(symbols.items()):
        if is_test(path): continue
        for name in names:
            matches={}
            for caller,line,kind in edges.get(path,[]):
                if is_test(caller) and kind in ('references '+name,'likely reference to '+name):
                    matches[caller]=min(line,matches.get(caller,line))
            ranked=sorted(matches,key=lambda p:(p not in changed,p))[:3]
            rows.append(dict(path=path,symbol=name,status='referenced' if ranked else 'no_reference',tests=[dict(path=p,line=matches[p],changed=p in changed) for p in ranked]))
    return rows
