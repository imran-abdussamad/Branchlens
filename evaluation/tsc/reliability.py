"""Replay 37 existing PRs with the exact approved dependency inputs, offline."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import tempfile

from scan import HERE, WORK, summarize
from evaluate_accuracy import site, coverage_evidence
from locked_types import analyze_locked, root_files
from trusted_snapshot import build, key


def load(path):
    return json.loads(path.read_text())


def provision(rows, work, dest):
    by_input = {}
    for sha, record in load(HERE/'compiler.json').items():
        folder = work/'installs'/record['inputs']
        if hashlib.sha256((folder/record['lock']).read_bytes()).hexdigest() != record['lock_sha256']:
            raise ValueError('Dependency reference drift')
        by_input[record['inputs']] = work/'types'/sha
    seen = set()
    for row in rows:
        for sha in (row['base'], row['head']):
            files = root_files(row['repo'], sha)
            raw = files.pop('package.json')
            digest = key(raw, next(iter(files.items()), None))
            if digest in seen:
                continue
            seen.add(digest)
            pkg = json.loads(raw)
            fields = ('name', 'version', 'dependencies', 'devDependencies', 'optionalDependencies',
                      'peerDependencies', 'peerDependenciesMeta', 'overrides')
            clean = {k: pkg[k] for k in fields if k in pkg}
            inputs = json.dumps(clean, sort_keys=True).encode()+files.get('pnpm-lock.yaml', b'')
            with tempfile.TemporaryDirectory() as tmp:
                manifest = Path(tmp)/'package.json'
                manifest.write_bytes(raw)
                for name, data in files.items():
                    (Path(tmp)/name).write_bytes(data)
                build(manifest, by_input[hashlib.sha256(inputs).hexdigest()], dest)


def run(label, folder):
    row = dict(pr=label['pr'], scored=label['expected'] is not None)
    with tempfile.TemporaryDirectory() as tmp:
        report = analyze_locked(Path(label['repo']).resolve(), label['base'], label['head'],
                                b'', Path(tmp), snapshots=folder, offline=True)
    predicted = set(map(site, report['findings']))
    row.update(incomplete=report['incomplete'], predictions=sorted(predicted),
               diagnostics=[{k:d[k] for k in ('kind','path','line','code')}
                            for d in report['compiler_diagnostics']],
               decision=report['decision'],
               preparation=report['dependency_preparation']['status'],
               gaps=[g[:350] for g in report['analysis_gaps']])
    if row['scored']:
        expected = set(map(site, label['expected']))
        row.update(tp=sorted(predicted & expected), fp=sorted(predicted-expected),
                   fn=sorted(expected-predicted))
    return row


if __name__ == '__main__':
    rows = load(HERE/'labels.json')+load(HERE/'extension/labels.json')
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(3) as pool:
        provision(rows, WORK, Path(tmp))
        report = summarize(list(pool.map(lambda row: run(row, Path(tmp)), rows)))
        report.update(coverage_evidence(report))
        print(json.dumps(report, indent=2))
