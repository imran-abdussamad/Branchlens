"""Check the unchanged 200-PR labels and an explicitly separate scope extension."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from check_queue import enumerate_tests

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from evaluate_accuracy import evidence, passes_precision_gate

PACKS = {'mitt': 'mitt', 'tiny-invariant': 'tiny', 'p-queue': 'queue',
         'consola': 'consola', 'defu': 'node', 'ky': 'ky', 'ofetch': 'ofetch',
         'tinybench': 'bench', 'valtio': 'react', 'zustand': 'react'}


def run(case):
    env = os.environ.copy()
    env.pop('BRANCHLENS_TYPES_BY_REVISION', None)
    env.pop('BRANCHLENS_DEPENDENCY_ROOT', None)
    pack = PACKS.get(Path(case['repo']).name)
    if pack:
        directory = HERE / 'packs' / pack
        if not (directory / 'node_modules').is_dir():
            raise ValueError(f'Prepare {pack} first')
        env['BRANCHLENS_DEPENDENCY_ROOT'] = str(directory)
    with tempfile.TemporaryDirectory() as tmp:
        manifest = Path(tmp) / 'case.json'
        manifest.write_text(json.dumps([case]))
        data = subprocess.check_output([sys.executable, 'evaluate_accuracy.py', str(manifest)],
                                       env=env, cwd=ROOT)
    return json.loads(data)['results'][0]


def summarize(rows):
    tp, fp, fn = (sum(len(r[key]) for r in rows) for key in ('tp', 'fp', 'fn'))
    incomplete = sum(r['incomplete'] for r in rows)
    result = dict(cases=len(rows), tp=tp, fp=fp, fn=fn,
                  precision=tp/(tp+fp) if tp+fp else None,
                  recall=tp/(tp+fn) if tp+fn else None, abstentions=incomplete)
    result.update(evidence(result))
    result['passes_targets'] = (passes_precision_gate(result)
                                and 5*tp >= 4*(tp+fn) and tp > 0
                                and 10*incomplete < len(rows))
    return result


def report(cases, rows):
    if len(cases) != 200 or len(rows) != len(cases):
        raise ValueError('Expected the complete Step 2 cohort')
    additional = json.loads((HERE / 'supplement.json').read_text())
    if enumerate_tests(cases[14]) != additional:
        raise ValueError('Unexpected supplemental test sites')
    extra = {(s['path'], s['line'], s['rule']) for s in additional}
    original, revised = [], []
    for i, (case, row) in enumerate(zip(cases, rows)):
        if (row['base'], row['head']) != (case['base'], case['head']):
            raise ValueError('Snapshot mismatch')
        item = dict(pr=case['pr'], tp=row['tp'], fp=row['fp'], fn=row['fn'],
                    incomplete=row['incomplete'], gaps=len(row['gaps']),
                    shared_only=len(row['gaps']) == 1 and
                    row['gaps'][0].startswith('Installed dependency declarations shared'))
        original.append(item)
        if i == 14:
            expected = {(s['path'], s['line'], s['rule']) for s in case['expected']} | extra
            predicted = set(map(tuple, row['tp'] + row['fp']))
            item = dict(item, tp=sorted(predicted & expected), fp=sorted(predicted - expected),
                        fn=sorted(expected - predicted))
        revised.append(item)
    return dict(original_labels=summarize(original), expanded_scope=summarize(revised),
                additional_179=summarize(original[21:]), shared_only=sum(x['shared_only'] for x in original),
                original_results=original, expanded_queue=revised[14])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jobs', type=int, default=1, choices=range(1, 9))
    args = parser.parse_args()
    os.chdir(ROOT)
    cases = json.loads((HERE.parent / 'step2/manifest.json').read_text())
    with ThreadPoolExecutor(args.jobs) as pool:
        result = report(cases, list(pool.map(run, cases)))
    print(json.dumps(result, indent=2))
    if not result['original_labels']['passes_targets']:
        sys.exit('The original cohort did not meet all three targets.')
