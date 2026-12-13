"""Replay the 200-case manifest from the BranchLens root. No installation or network."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from evaluate_accuracy import evidence, passes_precision_gate


def summarize(rows):
    tp, fp, fn = (sum(len(r[key]) for r in rows) for key in ('tp', 'fp', 'fn'))
    result = dict(cases=len(rows), tp=tp, fp=fp, fn=fn,
                precision=tp/(tp+fp) if tp+fp else None,
                recall=tp/(tp+fn) if tp+fn else None,
                abstentions=sum(r['incomplete'] for r in rows))
    result.update(evidence(result))
    return result


def run(case):
    env = os.environ.copy()
    env.pop('BRANCHLENS_DEPENDENCY_ROOT', None)
    if case['repo'].endswith('/p-queue'):
        if not (HERE/'deps/node_modules/eventemitter3/index.d.ts').is_file():
            raise ValueError('Prepare the pinned p-queue declarations first')
        env['BRANCHLENS_DEPENDENCY_ROOT'] = str(HERE/'deps')
    with tempfile.TemporaryDirectory() as tmp:
        manifest = Path(tmp)/'case.json'
        manifest.write_text(json.dumps([case]))
        data = subprocess.check_output([sys.executable, 'evaluate_accuracy.py', str(manifest)],
                                       env=env, cwd=ROOT)
    return json.loads(data)['results'][0]


def report(cases, rows):
    if len(cases) != len(rows):
        raise ValueError('Partial run')
    compact = []
    for case, row in zip(cases, rows):
        if (row['base'], row['head']) != (case['base'], case['head']):
            raise ValueError('Snapshot mismatch')
        compact.append(dict(pr=case['pr'], tp=row['tp'], fp=row['fp'], fn=row['fn'],
                            incomplete=row['incomplete'], gap_count=len(row['gaps']),
                            first_gap=row['gaps'][0].replace(str(ROOT), '.')[:250] if row['gaps'] else None))
    return dict(all_cases=summarize(rows), pilot=summarize(rows[:21]),
                additional=summarize(rows[21:]), results=compact)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jobs', type=int, default=1, choices=range(1, 9))
    args = parser.parse_args()
    cases = json.loads((HERE/'manifest.json').read_text())
    with ThreadPoolExecutor(args.jobs) as pool:
        result = report(cases, list(pool.map(run, cases)))
    print(json.dumps(result, indent=2))
    if not passes_precision_gate(result['all_cases']):
        sys.exit('Require 20 labelled predictions and a 95% Wilson lower bound above 90%.')
