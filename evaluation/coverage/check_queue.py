"""Enumerate stale EventEmitter calls in p-queue #234, separately from the pilot labels."""
import json
from pathlib import Path
import re
import subprocess

HERE = Path(__file__).resolve().parent
METHODS = ('on', 'off', 'once', 'emit', 'removeListener', 'addListener',
           'listenerCount', 'removeAllListeners', 'listeners', 'eventNames')


def enumerate_tests(case):
    def git(*args):
        return subprocess.check_output(['git', '-C', case['repo'], *args], text=True)

    if case['pr'] != 'https://github.com/sindresorhus/p-queue/pull/234':
        raise ValueError('Unexpected PR')
    if git('diff', '--name-only', case['base'], case['head'], '--', 'test'):
        raise ValueError('The test files must be unchanged')
    before, after = [git('show', case[key] + ':source/index.ts') for key in ('base', 'head')]
    if 'extends EventEmitter<' not in before or 'extends EventTarget' not in after:
        raise ValueError('Expected EventEmitter to EventTarget migration')
    sites = []
    pattern = re.compile(r'\bqueue\.(?:' + '|'.join(METHODS) + r')\(')
    for path in git('ls-tree', '-r', '--name-only', case['head'], 'test').splitlines():
        if not path.endswith('.ts'):
            continue
        source = git('show', case['head'] + ':' + path)
        for i, line in enumerate(source.splitlines(), 1):
            if pattern.search(line):
                if 'new PQueue' not in source:
                    raise ValueError('Check queue binding in ' + path)
                sites.append(dict(path=path, line=i, rule='Removed symbol reference'))
    return sites


if __name__ == '__main__':
    cases = json.loads((HERE.parent / 'step2/manifest.json').read_text())
    print(json.dumps(enumerate_tests(cases[14]), indent=2))
