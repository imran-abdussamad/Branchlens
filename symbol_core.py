import json, subprocess, os, re
from pathlib import Path
from review import AnalysisLimitExceeded, git, paths
from analysis_process import analysis_environment, node_command

MAX_FILE_BYTES = 2_000_000
# Trusted compiler packages can include generated DOM declarations above 2 MB.
MAX_DECLARATION_BYTES = 3_000_000
MAX_SNAPSHOT_BYTES = 32_000_000
MAX_SOURCE_FILES = 10_000
MAX_TREE_ENTRIES = 100_000
# npm lockfiles are never compiler input and are often larger than the file limit.
LOCKFILES = ('package-lock.json', 'npm-shrinkwrap.json')

def is_test_path(path):
    excluded = r'(^|/)(fixtures?|__fixtures__|mocks?|__mocks__|snapshots?|__snapshots__)(/|$)'
    included = r'(\.(test|spec)\.[cm]?[jt]sx?$|(^|/)(__tests__|tests?)/)'
    return not re.search(excluded, path, re.I) and bool(re.search(included, path, re.I))


# Only the operator can select the trusted declaration directory.
def declarations(root, gaps):
    dependencies={}
    if not root.is_dir() or root.is_symlink():
        gaps.append('Missing or symlinked dependency snapshot: '+root.name)
        return dependencies
    total_dependencies=0
    for directory, dirs, names in os.walk(root, followlinks=False):
        dirs[:]=[d for d in dirs if d not in ('.git','.branchlens') and not (Path(directory)/d).is_symlink()]
        for name in names:
            f=Path(directory)/name
            rel=f.relative_to(root).as_posix()
            if 'node_modules' not in rel.split('/') or f.is_symlink() or not f.is_file():
                continue
            config = name.startswith('tsconfig.') and name.endswith('.json')
            if not (config or name == 'package.json' or name.endswith(('.d.ts', '.d.mts', '.d.cts'))):
                continue
            size=f.stat().st_size
            limit = MAX_FILE_BYTES if name.endswith('.json') else MAX_DECLARATION_BYTES
            if size>limit:
                gaps.append('Dependency declaration exceeds file limit: '+rel)
                continue
            total_dependencies+=size
            if total_dependencies>MAX_SNAPSHOT_BYTES or len(dependencies)>=MAX_SOURCE_FILES:
                raise AnalysisLimitExceeded('Dependency declarations exceed analysis resource limits')
            dependencies[rel]=f.read_text(errors='replace')
    if not dependencies:
        gaps.append('Empty dependency snapshot: '+root.name)
    return dependencies


def analyze_core(repo,base,head,*,revision_types=None,approved=None):
    oversized=set()
    def snapshot(ref):
        result={}
        total = 0
        entries=git(repo,'ls-tree','-rlz',ref).split(b'\0')
        if len(entries)>MAX_TREE_ENTRIES+1:
            raise AnalysisLimitExceeded('Repository tree exceeds entry limit')
        for entry in entries:
            if not entry:
                continue
            meta, raw = entry.split(b'\t',1)
            mode, kind, oid, size = meta.split()
            path = raw.decode('utf-8','strict')
            if kind != b'blob' or mode == b'120000':
                continue
            if (path.endswith(('.ts','.tsx','.mts','.cts','.json')) or
                    is_test_path(path) and path.endswith(('.js','.jsx','.mjs','.cjs'))) and not any(x in path.split('/') for x in ('node_modules','.branchlens')):
                count = int(size)
                if path.endswith('.json'):
                    if path.rsplit('/',1)[-1] in LOCKFILES:
                        continue
                    if count > MAX_FILE_BYTES:
                        oversized.add(path)
                        continue
                total += count
                if count > MAX_FILE_BYTES or total > MAX_SNAPSHOT_BYTES or len(result) >= MAX_SOURCE_FILES:
                    raise AnalysisLimitExceeded('Repository snapshot exceeds analysis resource limits')
                result[path]=git(repo,'cat-file','blob',oid.decode('ascii')).decode('utf-8','replace')
        return result
    changed=paths(git(repo,'diff','--name-only','-z',base,head))
    gaps=['Unsupported changed source: '+p for p in changed if p.endswith(('.py','.go'))]
    dependencies={}
    revision_root=revision_types or os.environ.get('BRANCHLENS_TYPES_BY_REVISION')
    shared_root=os.environ.get('BRANCHLENS_DEPENDENCY_ROOT')
    if revision_root and shared_root:
        raise ValueError('Choose either per-revision declarations or a shared root')
    before,after=snapshot(base),snapshot(head)
    if shared_root and approved is None and any(Path(shared_root).glob('*.json.gz')):
        from locked_types import approved_pair
        try:
            approved, _ = approved_pair(repo, base, head, Path(shared_root))
        except (ValueError, TypeError, OSError, EOFError, AttributeError, KeyError):
            gaps.append('Missing matching dependency approvals for base or head')
            shared_root = None
    if approved is not None:
        before.update(approved[base])
        after.update(approved[head])
    elif revision_root:
        for ref,files in ((base,before),(head,after)):
            sha=git(repo,'rev-parse','--verify','--end-of-options',ref+'^{commit}').decode().strip()
            if revision_types is None or (Path(revision_root)/sha).exists():
                files.update(declarations(Path(revision_root)/sha, gaps))
    elif shared_root:
        dependencies=declarations(Path(shared_root), gaps)
        gaps.append('Installed dependency declarations shared across revisions; dependency version changes are not verified')
    gaps.extend('JSON file exceeds analysis file limit: '+p for p in sorted(oversized))
    data=dict(dependencies=dependencies,base=before,head=after,base_sha=base,head_sha=head,changed=changed,gaps=gaps)
    return json.loads(subprocess.check_output(node_command('symbol_core.cjs'),input=json.dumps(data).encode(),timeout=120,env=analysis_environment()))
