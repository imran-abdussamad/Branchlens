"""Defense in depth for trusted Node adapters processing untrusted source.

Node 22.13+ is required. The permission model is not an OS sandbox.
"""
import os
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parent
ADAPTERS = frozenset({'symbol_core.cjs', 'frontend.cjs', 'resolve.cjs'})


def analysis_environment():
    # Do not inherit OAuth credentials, NODE_OPTIONS, proxy settings or app secrets.
    return {key: os.environ[key] for key in ('PATH', 'SYSTEMROOT', 'WINDIR', 'LANG', 'LC_ALL')
            if key in os.environ}


def node_command(adapter):
    name = Path(adapter).name
    if name not in ADAPTERS:
        raise ValueError('Unknown analysis adapter')
    backend = os.environ.get('BRANCHLENS_ANALYZER_BACKEND', 'local')
    if backend == 'container':
        docker = shutil.which('docker')
        if not docker:
            raise RuntimeError('Container analyzer requires Docker')
        image = os.environ.get('BRANCHLENS_ANALYZER_IMAGE', 'branchlens-analyzer:local')
        return [docker, 'run', '--rm', '-i', '--network=none', '--read-only',
                '--cap-drop=ALL', '--security-opt=no-new-privileges', '--memory=1g',
                '--cpus=1', '--pids-limit=64', '--user=1000:1000',
                '--pull=never', '--entrypoint=timeout', image, '--signal=KILL', '50s', 'node', '--permission', '--max-old-space-size=512',
                '--allow-fs-read=/app/' + name, '--allow-fs-read=/app/framework.cjs',
                '--allow-fs-read=/app/vendor/*', '/app/' + name]
    if backend != 'local':
        raise ValueError('Unknown analyzer backend')
    node = shutil.which('node')
    if not node:
        raise RuntimeError('Node.js is required for analysis')
    # No write, subprocess or worker permissions. Only shipped adapter files
    # and the vendored compiler may be read.
    reads = [ROOT / name, ROOT / 'framework.cjs', ROOT / 'vendor' / '*']
    return [node, '--permission', '--max-old-space-size=512',
            *('--allow-fs-read=' + str(path) for path in reads), str(ROOT / name)]
