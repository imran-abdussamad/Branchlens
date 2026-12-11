"""Evaluate independently labelled local Git snapshots; never execute project code.

Manifest is JSON: [{"repo":"/trusted/local/checkout","base":"<sha>","head":"<sha>",
"expected":[{"path":"src/caller.ts","line":12,"rule":"Call compatibility"}]}].
Labels must be prepared independently of BranchLens outputs.
"""
import argparse
import json
import math
from pathlib import Path
import re
import time
from symbol_core import analyze_core
from agent_tools import revision

def site(row):
    if not isinstance(row['path'],str) or type(row['line']) is not int or row['line']<1 or not isinstance(row['rule'],str):
        raise ValueError('Invalid site label')
    return (row['path'],row['line'],row['rule'])

def evaluate(cases):
    tp=fp=fn=abstentions=0
    rows=[]
    for case in cases:
        repo=Path(case['repo']).resolve()
        for key in ('base','head'):
            if not re.fullmatch('[0-9a-f]{40}',case[key]) or revision(repo,case[key])!=case[key]:
                raise ValueError('Use immutable full commit SHAs')
        expected=set(map(site,case['expected']))
        started=time.monotonic()
        try:
            report=analyze_core(repo,case['base'],case['head'])
            predicted=set(map(site,report['findings']))
            incomplete=bool(report['incomplete'])
        except Exception as exc:
            predicted=set()
            incomplete=True
            report={'analysis_gaps':[type(exc).__name__]}
        hit=expected & predicted
        extra=predicted-expected
        missed=expected-predicted
        tp+=len(hit);fp+=len(extra);fn+=len(missed);abstentions+=int(incomplete)
        rows.append(dict(repo=str(repo),base=case['base'],head=case['head'],
                         tp=sorted(hit),fp=sorted(extra),fn=sorted(missed),
                         incomplete=incomplete,gaps=report['analysis_gaps'],
                         seconds=round(time.monotonic()-started,3)))
    return dict(
        cases=len(cases), tp=tp, fp=fp, fn=fn,
        precision=tp/(tp+fp) if tp+fp else None,
        recall=tp/(tp+fn) if tp+fn else None,
        precision_95ci=wilson_interval(tp, tp + fp),
        recall_95ci=wilson_interval(tp, tp + fn),
        abstentions=abstentions, results=rows,
    )

def wilson_interval(successes, total, z=1.96):
    """Return a two-sided Wilson score interval, or None for an undefined rate."""
    if type(successes) is not int or type(total) is not int or total < 0 or not 0 <= successes <= total:
        raise ValueError('Invalid binomial counts')
    if total == 0:
        return None
    if not math.isfinite(z) or z <= 0:
        raise ValueError('Invalid confidence multiplier')
    proportion = successes / total
    z2 = z * z
    denominator = 1 + z2 / total
    center = (proportion + z2 / (2 * total)) / denominator
    margin = z * math.sqrt(
        proportion * (1 - proportion) / total + z2 / (4 * total * total)
    ) / denominator
    return [max(0.0, center - margin), min(1.0, center + margin)]


def passes_precision_gate(result):
    # Compare exact counts so a rounded display value cannot change the decision.
    return 10 * result['tp'] > 9 * (result['tp'] + result['fp'])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest',type=Path)
    parser.add_argument('--require-release-precision', action='store_true',
                        help='Exit unsuccessfully unless measured precision exceeds 90 percent')
    args=parser.parse_args()
    cases=json.loads(args.manifest.read_text())
    if not isinstance(cases,list) or not cases:
        parser.error('Provide a nonempty independently labelled corpus')
    result = evaluate(cases)
    print(json.dumps(result, indent=2))
    if args.require_release_precision and not passes_precision_gate(result):
        parser.exit(1, 'Precision gate requires measurable precision strictly above 90 percent.\n')
