"""Measure every preselected pair in both dependency modes after freezing tsc labels."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from disk import HERE, WORK, SAMPLE

ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from evaluate_accuracy import evidence


def prepare_types():
    mapping = json.loads((WORK/'mapping.json').read_text())
    for sha, key in mapping.items():
        src = WORK/'installs'/key
        if not (src/'success').is_file():
            continue
        dest = WORK/'types'/sha
        dest.mkdir(parents=True, exist_ok=True)
        for directory, dirs, files in os.walk(src/'node_modules'):
            directory = Path(directory)
            dirs[:] = [d for d in dirs if not (directory/d).is_symlink()]
            for name in files:
                if not (name.endswith(('.d.ts','.d.mts','.d.cts')) or name == 'package.json'
                        or name.startswith('tsconfig.') and name.endswith('.json')):
                    continue
                item = directory/name
                if item.is_symlink() or not item.is_file():
                    continue
                target = dest/item.relative_to(src)
                target.parent.mkdir(parents=True, exist_ok=True)
                if not target.exists():
                    os.link(item, target)


def run(args):
    case, label, installed = args
    env = os.environ.copy()
    for name in ('BRANCHLENS_TYPES_BY_REVISION','BRANCHLENS_DEPENDENCY_ROOT'):
        env.pop(name, None)
    if installed:
        env['BRANCHLENS_TYPES_BY_REVISION'] = str(WORK/'types')
    if any(case[k] != label[k] for k in ('pr', 'base', 'head')):
        raise ValueError('Label snapshot mismatch')
    eligible = label['expected'] is not None
    record = dict(pr=case['pr'], scored=eligible)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/'one.json'
        path.write_text(json.dumps([dict(case, expected=label['expected'] or [])]))
        try:
            output = subprocess.check_output([sys.executable, str(ROOT/'evaluate_accuracy.py'),
                                              str(path)], env=env, timeout=200)
            row = json.loads(output)['results'][0]
        except (subprocess.SubprocessError, OSError) as exc:
            return dict(record, scored=False, incomplete=True, failure=type(exc).__name__)
    record.update(incomplete=row['incomplete'], gaps=len(row['gaps']),
                  first_gap=row['gaps'][0].replace(str(ROOT), '.')[:300] if row['gaps'] else None,
                  gap_details=[g.replace(str(ROOT), '.')[:500] for g in row['gaps']],
                  predictions=row['tp']+row['fp'])
    if eligible:
        record.update({k: row[k] for k in ('tp','fp','fn')})
    return record


def summarize(rows):
    scored = [r for r in rows if r['scored']]
    tp, fp, fn = (sum(len(r[k]) for r in scored) for k in ('tp','fp','fn'))
    stats = dict(cases=len(rows), scored=len(scored), tp=tp, fp=fp, fn=fn,
                 abstentions=sum(row['incomplete'] for row in rows),
                 precision=tp/(tp+fp) if tp+fp else None, recall=tp/(tp+fn) if tp+fn else None)
    return dict(stats, **evidence(stats), results=rows)


if __name__ == '__main__':
    labels = json.loads((HERE/'labels.json').read_text())
    if len(labels) != len(SAMPLE):
        raise ValueError('Every sampled pair needs a reference status')
    prepare_types()
    output = {}
    with ThreadPoolExecutor(4) as pool:
        for mode in ('without_types','installed_types'):
            output[mode] = summarize(list(pool.map(run, [(c, l, mode=='installed_types')
                                                        for c, l in zip(SAMPLE, labels)])))
    print(json.dumps(output, indent=2))
