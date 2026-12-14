"""Select candidates from local historical pools by Git metadata only."""
from pathlib import Path
import json
import re
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
HOLDOUT = {'valtio', 'zustand', 'tinybench'}
DEV = {'ky', 'ofetch', 'p-queue', 'consola', 'tinyspy', 'ufo'}
patterns = {
    'revert': r'^revert',
    'fix-forward': r'^(?:fix|correct|restore|repair).*\b(?:tsc|typescript|types?|type-check|compatibility|regression|compilation|build)\b',
    'breaking': r'^(?:feat[^:]*!:|refactor[^:]*!:|breaking|remove\b|drop\b|rename\b)|breaking change'
}


def git(name, *args):
    return subprocess.check_output(['git', '-C', 'pool/'+name, *args],
                                   stderr=subprocess.DEVNULL, timeout=30).decode().strip()


def select():
    prior = [json.loads((ROOT/path).read_text()) for path in (
        'step2/manifest.json', 'tsc/sample.json', 'tsc/extension/sample.json', 'tsc/api/sample.json')]
    seen = {c[k] for rows in prior for c in rows for k in ('base','head')}
    urls = {c['pr'] for rows in prior for c in rows}
    results = []
    for name in sorted(HOLDOUT | DEV):
        slug = json.loads(Path(f'pool/{name}.json').read_text())[0]['pr'].split('/pull/')[0]
        history = git(name, 'log', 'mainline', '--first-parent', '--format=%H %s').splitlines()
        for category, pattern in patterns.items():
            count = 0
            for entry in history:
                sha, _, title = entry.partition(' ')
                if not re.search(pattern, title, re.I):
                    continue
                try:
                    # The regression can predate the fix. Choose the most recent
                    # earlier edit to affected source files, never a reversed diff.
                    head = sha
                    if category != 'breaking':
                        source = git(name, 'diff', sha+'^', sha, '--name-only', '--', '*.ts', '*.tsx')
                        paths = [p for p in source.splitlines() if not re.search('test|fixture|spec',p)]
                        if not paths:
                            continue
                        head = git(name, 'log', '-1', '--format=%H', sha+'^', '--', *paths)
                    if not head or head in seen:
                        continue
                    base = git(name, 'rev-parse', '--verify', head+'^')
                    if base in seen or not all(git(name,'ls-tree',rev,'tsconfig.json') for rev in [base,head]):
                        continue
                    if not git(name, 'diff', base, head, '--name-only', '--', '*.ts', '*.tsx'):
                        continue
                    subject = git(name, 'log', '-1', '--format=%s', head)
                    match = re.search(r'\(#(\d+)\)$', subject)
                    pr = slug+'/pull/'+match.group(1) if match else None
                    if pr in urls:
                        continue
                except subprocess.CalledProcessError:
                    continue
                seen.update([base, head])
                if pr:
                    urls.add(pr)
                results.append(dict(repo='pool/'+name, base=base, head=head, pr=pr,
                                    compare=slug+'/compare/'+base+'...'+head, trigger=slug+'/commit/'+sha,
                                    category=category, split='holdout' if name in HOLDOUT else 'development'))
                count += 1
                if count == 3:
                    break
    return results


if __name__ == '__main__':
    print(json.dumps(select(), indent=2))
