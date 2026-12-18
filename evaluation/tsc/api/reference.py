"""Isolated on-disk TypeScript reference for original and frozen-test revisions."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import hashlib
import json
import os
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import disk
import diff

WORK = disk.WORK
SAMPLE = json.loads((HERE/'sample.json').read_text())


def frozen(case):
    repo = WORK/'objects'/Path(case['repo']).name
    if not repo.exists():
        subprocess.run(['git', 'init', '-q', '--bare', str(repo)], check=True)
        source = Path(case['repo']).resolve()/'objects'
        (repo/'objects/info/alternates').write_text(str(source)+'\n')

    def git(*args, data=None):
        return subprocess.check_output(['git', '-C', repo, *args], input=data)

    def entries(sha):
        return [line for line in git('ls-tree', '-z', sha).split(b'\0') if line]

    def test(entry):
        return entry.split(b'\t', 1)[1] == b'test'

    tests = [e for e in entries(case['base']) if test(e)]
    if not tests or not tests[0].startswith(b'040000 tree '):
        raise ValueError('No base test tree')
    kept = [e for e in entries(case['head']) if not test(e)]
    tree = git('mktree', '-z', data=b'\0'.join(kept+tests)+b'\0').decode().strip()
    identity = 'BranchLens <benchmark@example.invalid> 1700000000 +0000'
    raw = (f"tree {tree}\nparent {case['base']}\nauthor {identity}\ncommitter {identity}\n\n"
           f"Frozen tests for {case['head']}\n")
    head = git('hash-object', '-t', 'commit', '-w', '--stdin', data=raw.encode()).decode().strip()
    return dict(case, repo=str(repo.relative_to(Path.cwd())), head=head)


def compile_one(pair):
    sha, inputs = pair
    path = WORK/'source'/sha/'tsconfig.json'
    config = json.loads(path.read_text())
    if config.get('include') == ['source']:
        config['include'].append('test')
        path.write_text(json.dumps(config))
    elif 'test' not in config.get('include', []):
        raise ValueError('Unexpected test roots')
    disk.compile_snapshot(pair)


if __name__ == '__main__':
    arms = dict(original=SAMPLE, frozen=[frozen(c) for c in SAMPLE])
    disk.SAMPLE = SAMPLE + arms['frozen']
    mapping = disk.prepare()
    if '--install' in sys.argv:
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(disk.install, set(mapping.values())))
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(compile_one, [(s, k) for s, k in mapping.items() if not (WORK/(s+'.rc')).exists()]))
    records = {name: list(map(diff.compare, cases)) for name, cases in arms.items()}
    (WORK/'reference.json').write_text(json.dumps(records, indent=2))
    locks = {}
    for key in set(mapping.values()):
        directory = WORK/'installs'/key
        for name in ('package-lock.json', 'pnpm-lock.yaml'):
            if (directory/name).exists():
                locks[key] = hashlib.sha256((directory/name).read_bytes()).hexdigest()
    (WORK/'locks.json').write_text(json.dumps(locks, indent=2, sort_keys=True))
