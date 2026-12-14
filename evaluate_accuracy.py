"""Evaluate independently labelled local Git snapshots; never execute project code.

Manifest is JSON: [{"repo":"/trusted/local/checkout","base":"<sha>","head":"<sha>",
"expected":[{"path":"src/caller.ts","line":12,"rule":"Call compatibility"}]}].
Labels must be prepared independently of BranchLens outputs.
"""
import argparse
import json
from math import sqrt
from statistics import NormalDist
from pathlib import Path
import re
import time
from symbol_core import analyze_core
from agent_tools import revision

MIN_FINDINGS = 20
PRECISION_TARGET = 0.90
Z95 = NormalDist().inv_cdf(0.975)


def wilson_interval(successes, total):
    """Two-sided 95% score interval without a continuity correction."""
    if type(total) is not int or type(successes) is not int or not 0 <= successes <= total:
        raise ValueError('Expected integer counts with 0 <= successes <= total')
    if not total:
        return None
    p = successes / total
    z2 = Z95 * Z95
    center = successes + z2 / 2
    radius = Z95 * sqrt(successes * (1 - p) + z2 / 4)
    return (0.0 if successes == 0 else (center - radius) / (total + z2),
            1.0 if successes == total else (center + radius) / (total + z2))


def passes_precision_gate(result):
    total = result['tp'] + result['fp']
    interval = wilson_interval(result['tp'], total)
    return total >= MIN_FINDINGS and interval is not None and interval[0] > PRECISION_TARGET


def evidence(result):
    n = result['tp'] + result['fp']
    return dict(labelled_predictions=n,
                precision_wilson_95=wilson_interval(result['tp'], n),
                precision_gate_passed=passes_precision_gate(result),
                abstention_rate=result['abstentions']/result['cases'] if result['cases'] else None)


def coverage_evidence(result):
    positives = result['tp'] + result['fn']
    return dict(labelled_positives=positives,
                recall_wilson_95=wilson_interval(result['tp'], positives),
                coverage_gate_passed=result['cases'] > 0 and 10 * result['abstentions'] < result['cases'])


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
    result = dict(cases=len(cases),tp=tp,fp=fp,fn=fn,
                precision=tp/(tp+fp) if tp+fp else None,
                recall=tp/(tp+fn) if tp+fn else None,
                abstentions=abstentions,results=rows)

    result.update(evidence(result))
    result.update(coverage_evidence(result))
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest',type=Path)
    parser.add_argument('--require-release-precision', action='store_true',
                        help='Require at least 20 labelled predictions and a 95% Wilson lower bound above 90 percent')
    parser.add_argument('--require-coverage', action='store_true',
                        help='Require fewer than 10 percent incomplete reviews')
    args=parser.parse_args()
    cases=json.loads(args.manifest.read_text())
    if not isinstance(cases,list) or not cases:
        parser.error('Provide a nonempty independently labelled corpus')
    result = evaluate(cases)
    print(json.dumps(result, indent=2))
    if args.require_coverage and not result['coverage_gate_passed']:
        parser.exit(1, 'Require fewer than 10 percent incomplete reviews.\n')
    if args.require_release_precision and not passes_precision_gate(result):
        parser.exit(1, 'Require at least 20 labelled predictions and a 95% Wilson lower bound strictly above 90 percent.\n')
