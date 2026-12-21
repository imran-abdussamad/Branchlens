"""Offline entry point. The only consumer of Git protocol data."""
import json
import os
import socket
from pathlib import Path
import resource
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from offline_job import HEADER_LIMIT, PACK_LIMIT, fetch_request


def require_isolation():
    # Catch launcher drift before accepting any untrusted bytes.
    if os.geteuid() != 1000 or not (os.statvfs('/').f_flag & os.ST_RDONLY):
        raise RuntimeError('Unexpected user or writable root')
    if any(name != 'lo' for _, name in socket.if_nameindex()):
        raise RuntimeError('Unexpected network interface')
    if any(key.startswith(('GITHUB_', 'GH_', 'BRANCHLENS_', 'SSH_', 'TRIAGE_'))
           or key == 'WEBHOOK_SECRET' for key in os.environ):
        raise RuntimeError('Unexpected environment')


def unpack(stream, repo):
    subprocess.run(['git', 'init', '-q', '--bare', repo], check=True)
    if stream.read(13) != b'000dpackfile\n':
        raise ValueError('Missing pack')
    total = 0
    with tempfile.TemporaryFile() as pack:
        while True:
            prefix = stream.read(4)
            if prefix == b'0000':
                break
            size = int(prefix, 16) - 4
            if not 1 <= size <= 65516:
                raise ValueError('Invalid frame')
            frame = stream.read(size)
            total += size + 4
            if total > PACK_LIMIT or len(frame) != size or frame[0] != 1:
                raise ValueError('Invalid sideband')
            pack.write(frame[1:])
        if stream.read(5) not in (b'', b'0002'):
            raise ValueError('Unexpected trailer')
        pack.seek(0)
        subprocess.run(['git', '-C', repo, 'index-pack', '--stdin', '--strict'],
                       stdin=pack, stdout=subprocess.DEVNULL, check=True)


def review(stream, stage='review'):
    if stage == 'prepared':
        from locked_types import MAX_BUNDLE
        size = int.from_bytes(stream.read(4), 'big')
        if size > MAX_BUNDLE:
            raise ValueError('Excess dependency data')
        bundle = stream.read(size)
        if len(bundle) != size:
            raise ValueError('Truncated dependency data')
    line = stream.readline(HEADER_LIMIT)
    if not line.endswith(b'\n'):
        raise ValueError('Missing header')
    request = json.loads(line)
    base, head, config = request['base'], request['head'], request['config']
    fetch_request(base, head)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        repo = root / 'objects.git'
        unpack(stream, repo)
        if config is None and stage in ('plan', 'prepared', 'snapshots'):
            from review import git
            from locked_types import analyze_locked, plans, requests_for
            base = git(repo, 'merge-base', base, head).decode().strip()
            if stage == 'snapshots':
                return analyze_locked(repo, base, head, b'', root / 'types', offline=True)
            if stage == 'plan':
                from locked_types import approved_pair
                from trusted_snapshot import DIRECTORY
                try:
                    approved_pair(repo, base, head, DIRECTORY)
                    return []
                except (ValueError, TypeError, OSError, EOFError, AttributeError, KeyError):
                    pass
                return requests_for(plans(repo, base, head))
            return analyze_locked(repo, base, head, bundle, root / 'types')
        if config is None:
            from agent_tools import query
            return query(repo, root / 'cache', 'impact_of_diff', dict(base=base, head=head))
        from engine import analyze
        from store import init, transaction
        init(root)
        with transaction(root) as db:
            return analyze(repo, base, head, config, db)


if __name__ == '__main__':
    require_isolation()
    resource.setrlimit(resource.RLIMIT_FSIZE, (96_000_000, 96_000_000))
    json.dump(review(sys.stdin.buffer, sys.argv[1] if len(sys.argv) > 1 else 'review'), sys.stdout)
