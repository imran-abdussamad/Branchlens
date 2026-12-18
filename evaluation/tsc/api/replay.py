"""Score untouched PRs separately from counterfactual consumer tests."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sys
import subprocess

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from scan import WORK, summarize
from evaluate_accuracy import site
from symbol_core import analyze_core, declarations


def run(case):
    record = dict(pr=case['pr'], scored=True)
    try:
        report = analyze_core(Path(case['repo']).resolve(), case['base'], case['head'],
                              revision_types=WORK/'types')
    except Exception as exc:
        return dict(record, incomplete=True, scored=False, failure=type(exc).__name__)
    expected = set(map(site, case['expected']))
    predicted = set(map(site, report['findings']))
    return dict(record, incomplete=report['incomplete'], gaps=len(report['analysis_gaps']),
                first_gap=next(iter(report['analysis_gaps']), '')[:250],
                tp=sorted(expected & predicted), fp=sorted(predicted-expected),
                fn=sorted(expected-predicted))


def summarize_arm(arm, rows):
    result = summarize(rows)
    if arm == 'frozen':
        # Correlated sites in constructed pairs are ineligible for release evidence.
        result.pop('precision_wilson_95')
        result.pop('precision_gate_passed')
        result['release_eligible'] = False
    return result


if __name__ == '__main__':
    labels = json.loads((HERE/'labels.json').read_text())
    if json.loads((HERE/'locks.json').read_text()) != json.loads((WORK/'locks.json').read_text()):
        raise ValueError('Dependency inputs changed')
    if json.loads(subprocess.check_output([sys.executable, HERE/'labels.py'])) != labels:
        raise ValueError('Reference changed')
    os.environ.pop('BRANCHLENS_DEPENDENCY_ROOT', None)
    mapping = json.loads((WORK/'mapping.json').read_text())
    (WORK/'types').mkdir(exist_ok=True)
    for sha, key in mapping.items():
        folder = WORK/'approved'/key
        if not folder.exists():
            gaps = []
            files = declarations(WORK/'installs'/key, gaps)
            if gaps:
                raise ValueError(gaps)
            for path, text in files.items():
                dest = folder/path
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(text)
        dest = WORK/'types'/sha
        if not dest.exists():
            subprocess.run(['cp', '-al', folder, dest], check=True)
    with ThreadPoolExecutor(3) as pool:
        results = {arm: summarize_arm(arm, list(pool.map(run, rows))) for arm, rows in labels.items()}
    print(json.dumps(results, indent=2))
