"""Compile the preregistered development tranche without opening holdout source."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/'tsc'))
import disk

if __name__ == '__main__':
    disk.WORK = disk.WORK/'mined'
    disk.WORK.mkdir(exist_ok=True)
    disk.SAMPLE = json.loads((HERE/'development.json').read_text())
    permitted = {c['head'] for c in json.loads((HERE/'candidates.json').read_text())
                 if c['split'] == 'development'}
    if not all(c['head'] in permitted for c in disk.SAMPLE):
        raise ValueError('Expected development revisions only')
    mapping = disk.prepare()
    import diff
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(disk.install, sorted(set(mapping.values()))))
        list(pool.map(disk.compile_snapshot, mapping.items()))
    locks = {}
    for key in set(mapping.values()):
        lock = disk.WORK/'installs'/key/'package-lock.json'
        if lock.exists():
            locks[key] = hashlib.sha256(lock.read_bytes()).hexdigest()
    configured = list(map(diff.compare, disk.SAMPLE))
    for sha in mapping:
        path = disk.WORK/'source'/sha/'tsconfig.json'
        config = json.loads(path.read_text())
        config['include'] = ['source', 'test']
        config.setdefault('compilerOptions', {})['rootDir'] = '.'
        path.write_text(json.dumps(config))
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(disk.compile_snapshot, mapping.items()))
    rows = list(map(diff.compare, disk.SAMPLE))
    result = dict(locks=locks, configured=configured, rows=rows)
    (disk.WORK/'reference.json').write_text(json.dumps(result, indent=2))
