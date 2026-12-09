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
    node = shutil.which('node')
    if not node:
        raise RuntimeError('Node.js is required for analysis')
    # No write, subprocess or worker permissions. Only shipped adapter files
    # and the vendored compiler may be read.
    reads = [ROOT / name, ROOT / 'framework.cjs', ROOT / 'vendor' / '*']
    return [node, '--permission', '--max-old-space-size=512',
            *('--allow-fs-read=' + str(path) for path in reads), str(ROOT / name)]
