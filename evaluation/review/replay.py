"""Replay development cases only. Validate the original compiler evidence first."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/'tsc'))
from reliability import load, run, WORK, summarize, coverage_evidence
from trusted_snapshot import build, key


if __name__ == '__main__':
    folder = WORK/'mined'
    reference = load(folder/'reference.json')
    labels = load(HERE/'labels.json')
    for k in ('locks','configured'):
        if reference[k] != labels[k]:
            raise ValueError('Reference drift')
    for pair, row in zip(reference['rows'], labels['rows'], strict=True):
        if any(row[k] != v for k,v in pair.items()):
            raise ValueError('Test reference drift')
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(3) as pool:
        out = Path(tmp)
        for sha, inputs in load(folder/'mapping.json').items():
            manifest = folder/'source'/sha/'package.json'
            if not (out/(key(manifest.read_bytes())+'.json.gz')).exists():
                build(manifest, folder/'installs'/inputs, out)
        rows = list(pool.map(lambda label: run(label, out), labels['rows']))
        for row, label in zip(rows, labels['rows'], strict=True):
            row['head'] = label['head']
        report = summarize(rows)
        report.update(coverage_evidence(report))
        print(json.dumps(report, indent=2))
