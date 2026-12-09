"""Hosted review subprocess: JSON input/output, ephemeral cache, no app secrets."""
import json
import sys
import tempfile
from pathlib import Path
from engine import analyze
from store import init, transaction

def main():
    if sys.platform.startswith('linux'):
        import resource
        # Applies to this process and inherited child limits, not the API server.
        resource.setrlimit(resource.RLIMIT_FSIZE, (64_000_000, 64_000_000))
        resource.setrlimit(resource.RLIMIT_CPU, (240, 250))
    request = json.load(sys.stdin)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        init(root)
        with transaction(root) as db:
            report = analyze(Path(request['repo']), request['base'], request['head'], request['config'], db)
    json.dump(report, sys.stdout)

if __name__ == '__main__':
    main()
