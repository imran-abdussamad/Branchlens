"""Replay the public Action declaration strategy on the frozen corpus."""
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import json
import os
from pathlib import Path
import tempfile

from scan import HERE, SAMPLE, summarize
from evaluate_accuracy import site
from locked_types import analyze_locked, plans, requests_for, fetch_bundle


@lru_cache(maxsize=8)
def bundle(pins):
    return fetch_bundle(list(pins))


def run(pair, *, snapshots=None):
    case, label = pair
    if any(case[k] != label[k] for k in ('pr', 'base', 'head')):
        raise ValueError('Label snapshot mismatch')
    repo, base, head = Path(case['repo']).resolve(), case['base'], case['head']
    pins = requests_for(plans(repo, base, head))
    with tempfile.TemporaryDirectory() as tmp:
        report = analyze_locked(repo, base, head, bundle(tuple(pins)), Path(tmp), snapshots=snapshots)
    predicted = set(map(site, report['findings']))
    gaps = report['analysis_gaps']
    row = dict(pr=case['pr'], scored=label['expected'] is not None, incomplete=report['incomplete'],
               gaps=len(gaps), first_gap=gaps[0][:300] if gaps else None,
               gap_details=[g[:500] for g in gaps], predictions=sorted(predicted),
               preparation=report['dependency_preparation'])
    if row['scored']:
        expected = set(map(site, label['expected']))
        row.update(tp=sorted(predicted & expected), fp=sorted(predicted - expected),
                   fn=sorted(expected - predicted))
    return row


if __name__ == '__main__':
    for key in ('BRANCHLENS_TYPES_BY_REVISION', 'BRANCHLENS_DEPENDENCY_ROOT'):
        os.environ.pop(key, None)
    labels = json.loads((HERE/'labels.json').read_text())
    with ThreadPoolExecutor(3) as pool:
        print(json.dumps(summarize(list(pool.map(run, zip(SAMPLE, labels, strict=True)))), indent=2))
