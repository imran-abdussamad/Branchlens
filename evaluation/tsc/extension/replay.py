"""Replay the additional frozen pairs only after reviewing the on-disk diagnostics."""
from concurrent.futures import ThreadPoolExecutor
from functools import partial
import json
import os
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from auto import run
from scan import WORK, summarize
from trusted_snapshot import build, key

if __name__ == '__main__':
    for name in ('BRANCHLENS_TYPES_BY_REVISION', 'BRANCHLENS_DEPENDENCY_ROOT'):
        os.environ.pop(name, None)
    folder = WORK/'extension'
    mapping = json.loads((folder/'mapping.json').read_text())
    cases = json.loads((HERE/'sample.json').read_text())
    labels = json.loads((HERE/'labels.json').read_text())
    reference = json.loads((folder/'reference.json').read_text())
    for row, label in zip(reference, labels, strict=True):
        if any(label[k] != v for k, v in row.items()):
            raise ValueError('Reference diagnostics changed')
    original = json.loads((HERE.parent/'compiler.json').read_text())
    trees = {record['inputs']: WORK/'types'/sha for sha, record in original.items()
             if record['lock'] == 'package-lock.json'}
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(3) as pool:
        exported = set()
        for sha, inputs in mapping.items():
            manifest = folder/'source'/sha/'package.json'
            digest = key(manifest.read_bytes())
            if inputs in trees and digest not in exported:
                build(manifest, trees[inputs], Path(tmp))
                exported.add(digest)
        rows = pool.map(partial(run, snapshots=Path(tmp)), zip(cases, labels, strict=True))
        print(json.dumps(summarize(list(rows)), indent=2))
