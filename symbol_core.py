import json, subprocess, os
from pathlib import Path
from review import git,paths

def analyze_core(repo,base,head):
    def snapshot(ref):
        result={}
        for path in paths(git(repo,'ls-tree','-rz','--name-only',ref)):
            if path.endswith(('.ts','.tsx','.mts','.cts','package.json','.json')) and not any(x in path.split('/') for x in ('node_modules','.branchlens')):
                result[path]=git(repo,'show',ref+':'+path).decode('utf-8','replace')
        return result
    changed=paths(git(repo,'diff','--name-only','-z',base,head))
    gaps=['Unsupported changed source: '+p for p in changed if p.endswith(('.py','.go','.js','.jsx'))]
    # Explicit opt-in: installed dependency declarations, never execute package code.
    dependencies={}
    dep_root=os.environ.get('BRANCHLENS_DEPENDENCY_ROOT')
    if dep_root:
        root=Path(dep_root).resolve()
        for directory, dirs, names in os.walk(root, followlinks=False):
            dirs[:]=[d for d in dirs if d not in ('.git','.branchlens') and not (Path(directory)/d).is_symlink()]
            for name in names:
                f=Path(directory)/name
                rel=f.relative_to(root).as_posix()
                if 'node_modules' not in rel.split('/') or f.is_symlink() or not (name.endswith(('.d.ts','.d.mts','.d.cts')) or name=='package.json'): continue
                if f.stat().st_size>2_000_000: continue
                dependencies[rel]=f.read_text(errors='replace')
        gaps.append('Installed dependency declarations shared across revisions; dependency version changes are not verified')
    data=dict(dependencies=dependencies,base=snapshot(base),head=snapshot(head),base_sha=base,head_sha=head,changed=changed,gaps=gaps)
    return json.loads(subprocess.check_output(['node',str(Path(__file__).with_name('symbol_core.cjs'))],input=json.dumps(data).encode(),timeout=120))
