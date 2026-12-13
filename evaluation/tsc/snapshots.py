"""Provision the frozen lockless trees and replay the combined Action strategy."""
from functools import partial
import hashlib
import json
import os
from pathlib import Path
import tempfile

from auto import run
from scan import HERE, SAMPLE, WORK, ThreadPoolExecutor, summarize
from trusted_snapshot import build, key


def provision(output):
    records = json.loads((HERE/'compiler.json').read_text())
    seen = {}
    for sha, record in records.items():
        if record['lock'] != 'package-lock.json':
            continue
        folder = WORK/'installs'/record['inputs']
        lock = (folder/'package-lock.json').read_bytes()
        if hashlib.sha256(lock).hexdigest() != record['lock_sha256']:
            raise ValueError('Reference lock mismatch')
        manifest = WORK/'source'/sha/'package.json'
        digest = key(manifest.read_bytes())
        if digest in seen:
            if seen[digest] != record['lock_sha256']:
                raise ValueError('Ambiguous snapshot')
            continue
        seen[digest] = record['lock_sha256']
        build(manifest, WORK/'types'/sha, output)


if __name__ == '__main__':
    for name in ('BRANCHLENS_TYPES_BY_REVISION', 'BRANCHLENS_DEPENDENCY_ROOT'):
        os.environ.pop(name, None)
    labels = json.loads((HERE/'labels.json').read_text())
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(3) as pool:
        provision(Path(tmp))
        rows = pool.map(partial(run, snapshots=Path(tmp)), zip(SAMPLE, labels, strict=True))
        print(json.dumps(summarize(list(rows)), indent=2))
