"""Compile frozen pairs with previously installed, hash-matched dependency sets."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import disk

if __name__ == '__main__':
    reference = json.loads((HERE.parent/'compiler.json').read_text())
    by_key = {item['inputs']: item for item in reference.values()}
    previous = disk.WORK
    disk.WORK = previous/'extension'
    disk.WORK.mkdir(exist_ok=True)
    (disk.WORK/'installs').mkdir(exist_ok=True)
    disk.SAMPLE = json.loads((HERE/'sample.json').read_text())
    mapping = disk.prepare()
    for key in set(mapping.values()):
        record = by_key[key]
        folder = previous/'installs'/key
        lock = folder/record['lock']
        if hashlib.sha256(lock.read_bytes()).hexdigest() != record['lock_sha256']:
            raise ValueError('Reference installation lock mismatch')
        dest = disk.WORK/'installs'/key
        for name in ('success', 'node_modules'):
            if not (dest/name).exists():
                (dest/name).symlink_to(folder/name)
    import diff
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(disk.compile_snapshot, mapping.items()))
    rows = list(map(diff.compare, disk.SAMPLE))
    (disk.WORK/'reference.json').write_text(json.dumps(rows, indent=2))
