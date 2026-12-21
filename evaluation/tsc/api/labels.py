"""Reviewed tsc differences only. No BranchLens analysis imports."""
from pathlib import Path
import json
import subprocess

HERE = Path(__file__).resolve().parent
reviews = {
    '848': 'No new diagnostic.',
    '834': 'New accesses and missing callback returns in edited tests.',
    '829': 'Assignments to error.name in callbacks, not failed calls.',
    '827': 'Changed callback return locations. The boolean callback at context.ts:139 already failed at base.',
    '626': 'The failing withAbortSignal invocation is newly introduced.',
    '624': 'No new diagnostic.',
    '618': 'No new diagnostic.',
}
members = {
    '827': [('test/context.ts', 38), ('test/http-error.ts', 230)],
    '829': [('test/context.ts', 38), ('test/hooks.ts', 985), ('test/hooks.ts', 988), ('test/http-error.ts', 214)]
}


def make():
    sites = json.loads(subprocess.check_output(['node', HERE/'sites.cjs']))
    rows = json.loads(Path('tsc-work/reference.json').read_text())
    for arm, cases in rows.items():
        for row in cases:
            number = row['pr'].split('/')[-1]
            if row['status'] != 'compiled':
                raise ValueError('Re-review unscorable compiler outputs')
            expected = []
            row['review'] = reviews[number]
            if arm == 'frozen' and number in members:
                row['review'] = 'Existing hook member accesses fail. Exclude destructuring and parameter inference errors.'
                expected = [dict(path=p, line=n, rule='Removed symbol reference') for p, n in members[number]]
                if number == '827':
                    row['review'] += ' Include unchanged calls with new TS2322 hook incompatibilities once per site.'
                    calls = sorted({(s['path'], s['line']) for s in sites})
                    expected.extend(dict(path=p, line=n, rule='Call compatibility') for p, n in calls)
            elif arm == 'frozen' and not row['added']:
                row['review'] = 'No new diagnostic.'
            row['expected'] = expected
    return rows


if __name__ == '__main__':
    print(json.dumps(make(), indent=2))
