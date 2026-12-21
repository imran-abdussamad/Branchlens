"""Build and read operator-provisioned declarations for lockless repositories."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path

from symbol_core import (MAX_DECLARATION_BYTES, MAX_FILE_BYTES, MAX_SNAPSHOT_BYTES,
                         MAX_SOURCE_FILES, declarations)

DIRECTORY = Path(__file__).resolve().with_name('trusted-snapshots')
MAX_JSON = 48_000_000
LOCKS = ('package-lock.json', 'npm-shrinkwrap.json', 'pnpm-lock.yaml', 'yarn.lock',
         'bun.lock', 'bun.lockb')


def key(raw, lock=None):
    manifest = json.loads(raw)
    if len(raw) > MAX_FILE_BYTES or not isinstance(manifest, dict) or 'workspaces' in manifest:
        raise ValueError('Expected a single root manifest')
    if lock is None:
        return hashlib.sha256(raw).hexdigest()
    name, data = lock
    if name not in ('package-lock.json', 'pnpm-lock.yaml') or not 0 < len(data) <= MAX_FILE_BYTES:
        raise ValueError('Unsupported lock')
    return hashlib.sha256(name.encode()+b'\0'+hashlib.sha256(raw).digest()+data).hexdigest()


def validate(files):
    if not isinstance(files, dict) or not 0 < len(files) <= MAX_SOURCE_FILES:
        raise ValueError('Invalid snapshot file count')
    total = 0
    for path, text in files.items():
        parts = path.split('/')
        name = parts[-1]
        config = name == 'package.json' or name.startswith('tsconfig.') and name.endswith('.json')
        if (parts[0] != 'node_modules' or len(parts) < 3 or '\\' in path or '\0' in path
                or any(p in ('', '.', '..') for p in parts)
                or not (config or name.endswith(('.d.ts', '.d.mts', '.d.cts')))):
            raise ValueError('Invalid snapshot entry')
        size = len(text.encode())
        total += size
        if size > (MAX_FILE_BYTES if config else MAX_DECLARATION_BYTES) or total > MAX_SNAPSHOT_BYTES:
            raise ValueError('Snapshot exceeds declaration limit')


def build(manifest, tree, output):
    locks = [manifest.with_name(name) for name in LOCKS if manifest.with_name(name).exists()]
    if len(locks) > 1:
        raise ValueError('Ambiguous lockfiles')
    lock = (locks[0].name, locks[0].read_bytes()) if locks else None
    digest = key(manifest.read_bytes(), lock)
    gaps = []
    files = declarations(tree, gaps)
    if gaps:
        raise ValueError('Cannot export an incomplete declaration tree')
    validate(files)
    raw = json.dumps(dict(manifest=digest, files=files), sort_keys=True, ensure_ascii=False).encode()
    if len(raw) > MAX_JSON:
        raise ValueError('Snapshot exceeds transport limit')
    output.mkdir(parents=True, exist_ok=True)
    target = output / (digest+'.json.gz')
    with target.open('xb') as stream:
        stream.write(gzip.compress(raw, compresslevel=4, mtime=0))
    return target


def read(directory, raw, lock=None):
    digest = key(raw, lock)
    source = directory / (digest+'.json.gz')
    if source.is_symlink() or not source.is_file() or source.stat().st_size > MAX_JSON:
        raise ValueError('No matching snapshot')
    with gzip.open(source) as stream:
        payload = stream.read(MAX_JSON+1)
    if len(payload) > MAX_JSON:
        raise ValueError('Oversized snapshot')
    record = json.loads(payload)
    if record['manifest'] != digest:
        raise ValueError('Mismatched snapshot')
    validate(record['files'])
    return digest, record['files']


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path, help='Approved package.json')
    parser.add_argument('tree', type=Path, help='Trusted directory containing node_modules')
    parser.add_argument('--output', type=Path, default=DIRECTORY)
    args = parser.parse_args()
    print(build(args.manifest, args.tree, args.output))
