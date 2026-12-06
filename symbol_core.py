import json, subprocess, os, io
from pathlib import Path
from review import git,paths

def snapshot(repo, ref):
    entries = []
    for row in git(repo, 'ls-tree', '-rz', ref).split(b'\0'):
        if not row:
            continue
        meta, raw_path = row.split(b'\t', 1)
        _, kind, oid = meta.split()
        path = raw_path.decode('utf-8', 'replace')
        if kind == b'blob' and path.endswith(('.ts','.tsx','.mts','.cts','.json')) and not any(x in path.split('/') for x in ('node_modules','.branchlens')):
            entries.append((path, oid))
    if not entries:
        return {}
    raw = subprocess.check_output(['git', '-C', str(repo), 'cat-file', '--batch'],
                                  input=b''.join(oid + b'\n' for _, oid in entries))
    stream = io.BytesIO(raw)
    result = {}
    for path, oid in entries:
        header = stream.readline().split()
        if len(header) != 3 or header[:2] != [oid, b'blob']:
            raise ValueError('Unexpected Git blob header for ' + path)
        size = int(header[2])
        data = stream.read(size)
        if len(data) != size or stream.read(1) != b'\n':
            raise ValueError('Truncated Git blob for ' + path)
        result[path] = data.decode('utf-8', 'replace')
    return result


def analyze_core(repo,base,head):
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
    data=dict(dependencies=dependencies,base=snapshot(repo,base),head=snapshot(repo,head),base_sha=base,head_sha=head,changed=changed,gaps=gaps)
    return json.loads(subprocess.check_output(['node',str(Path(__file__).with_name('symbol_core.cjs'))],input=json.dumps(data).encode(),timeout=120))
