"""Linux reference run. Run from a disposable checkout using the fixed sample only."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tarfile

HERE = Path(__file__).resolve().parent
WORK = Path('tsc-work').resolve()
NODE = Path(shutil.which('node')).resolve().parents[1]
SAMPLE = json.loads((HERE/'sample.json').read_text())


def git(case, *args):
    return subprocess.check_output(['git', '-C', case['repo'], *args])


def prepare():
    snapshots = {}
    for case in SAMPLE:
        for sha in (case['base'], case['head']):
            if sha in snapshots:
                continue
            if not re.fullmatch('[0-9a-f]{40}', sha):
                raise ValueError('Expected a commit ID')
            src = WORK/'source'/sha
            src.mkdir(parents=True, exist_ok=True)
            (src/"node_modules").mkdir(exist_ok=True)
            with tarfile.open(fileobj=io.BytesIO(git(case, 'archive', sha))) as archive:
                for member in archive:
                    if member.isfile() and 'node_modules' not in Path(member.name).parts:
                        archive.extract(member, src, filter='data')
            pkg = json.loads((src/'package.json').read_text())
            fields = ('name', 'version', 'dependencies', 'devDependencies', 'optionalDependencies',
                      'peerDependencies', 'peerDependenciesMeta', 'overrides')
            clean = {k: pkg[k] for k in fields if k in pkg}
            payload = json.dumps(clean, sort_keys=True).encode()
            lock = src/'pnpm-lock.yaml'
            frozen = lock.read_bytes() if lock.exists() else b''
            if re.search(rb'(?:https?://|git\+|\bfile:|\blink:|workspace:)', payload + frozen):
                raise ValueError('Review non-registry dependencies')
            key = hashlib.sha256(payload + frozen).hexdigest()
            dest = WORK/'installs'/key
            dest.mkdir(parents=True, exist_ok=True)
            (dest/'package.json').write_bytes(payload)
            if frozen:
                (dest/lock.name).write_bytes(frozen)
            snapshots[sha] = key
    (WORK/'mapping.json').write_text(json.dumps(snapshots, indent=2))
    return snapshots


def stage_reference_locks(mapping):
    """Bind the original 23-pair replay to the reviewed install inputs."""
    reference = json.loads((HERE/'compiler.json').read_text())
    if mapping != {sha: row['inputs'] for sha, row in reference.items()}:
        raise ValueError('Frozen dependency input mapping changed')
    for key in set(mapping.values()):
        records = {(r['lock'], r['lock_sha256']) for r in reference.values()
                   if r['inputs'] == key}
        if len(records) != 1:
            raise ValueError(f'Conflicting lock records for {key}')
        name, digest = records.pop()
        folder = WORK/'installs'/key
        target = folder/name
        npm = name == 'package-lock.json'
        source = HERE/'npm-locks'/(key+'.json') if npm else target
        data = source.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f'Frozen lock hash mismatch for {key}')
        if npm:
            if (folder/'pnpm-lock.yaml').exists():
                raise ValueError(f'Unexpected pnpm lock for {key}')
            if target.exists() and target.read_bytes() != data:
                raise ValueError(f'Stale npm lock for {key}. Use a clean tsc-work directory')
            if not target.exists():
                if (folder/'success').exists():
                    raise ValueError(f'Cached install without a lock for {key}')
                target.write_bytes(data)


def sandbox(args, install):
    privileged = os.environ.get('BRANCHLENS_PRIVILEGED_SANDBOX') == '1'
    flags = ['bwrap', '--die-with-parent', '--new-session', '--unshare-pid', '--unshare-ipc',
             '--unshare-uts', '--ro-bind', '/usr', '/usr', '--symlink', 'usr/bin', '/bin',
             '--symlink', 'usr/lib', '/lib', '--symlink', 'usr/lib64', '/lib64',
             '--ro-bind', str(NODE), '/node', '--proc', '/proc', '--dev', '/dev',
             '--tmpfs', '/tmp', '--clearenv', '--setenv', 'PATH', '/node/bin:/usr/bin',
             '--setenv', 'HOME', '/tmp', '--setenv', 'CI', 'true']
    if install:
        if privileged:
            # Hosted runners may disable unprivileged user namespaces. Use the
            # runner's sudo capability for the mount namespace; install scripts
            # remain disabled and the writable install tree is chowned afterward.
            flags = ['sudo'] + flags
        else:
            flags += ['--unshare-user']
        flags += ['--ro-bind', '/etc/resolv.conf', '/etc/resolv.conf',
                  '--ro-bind', '/etc/ssl/certs', '/etc/ssl/certs']
        for name in ('HTTPS_PROXY', 'HTTP_PROXY', 'NO_PROXY', 'NODE_EXTRA_CA_CERTS'):
            if name in os.environ:
                flags += ['--setenv', name, os.environ[name]]
    elif privileged:
        # The compiler must not access the network. Root creates the network
        # namespace; bubblewrap still restricts its filesystem and processes.
        flags = ['sudo', 'unshare', '-n', '--'] + flags
    else:
        flags = ['unshare', '-Urn', '--'] + flags
    return flags + args


def verify_frozen_locks(mapping, phase):
    """Check reviewed lock bytes at phase boundaries to identify unexpected mutation."""
    reference = json.loads((HERE/'compiler.json').read_text())
    for sha, record in reference.items():
        if mapping.get(sha) != record['inputs']:
            raise ValueError(f'{phase}: dependency mapping drift for {sha}')
        lock = WORK/'installs'/record['inputs']/record['lock']
        if not lock.is_file():
            raise ValueError(f'{phase}: missing frozen lock for {sha}: {lock}')
        actual = hashlib.sha256(lock.read_bytes()).hexdigest()
        expected = record['lock_sha256']
        if actual != expected:
            raise ValueError(
                f'{phase}: lock hash drift for {sha}; path={lock}; '
                f'expected={expected}; actual={actual}; bytes={lock.stat().st_size}'
            )


def install(key):
    folder = WORK/'installs'/key
    if (folder/'success').exists():
        return 0
    options = ['--bind', str(folder), '/work', '--chdir', '/work']
    frozen_npm_lock = folder/'package-lock.json'
    if frozen_npm_lock.is_file():
        # npm ci only needs to read the reviewed lockfile. Mount that evidence
        # read-only so npm cannot silently rewrite it during installation.
        options += ['--ro-bind', str(frozen_npm_lock), '/work/package-lock.json']
    lock_digest = hashlib.sha256(frozen_npm_lock.read_bytes()).hexdigest() if frozen_npm_lock.is_file() else None
    if (folder/'pnpm-lock.yaml').exists():
        pnpm = Path('harness/node_modules/pnpm').resolve()
        options += ['--ro-bind', str(pnpm), '/pnpm', 'node', '/pnpm/bin/pnpm.cjs',
                    'install', '--frozen-lockfile', '--node-linker=hoisted',
                    '--ignore-scripts', '--ignore-pnpmfile', '--fetch-retries=1']
    elif lock_digest:
        # npm install may rewrite lock metadata with the runner's npm version.
        # npm ci consumes the frozen lock without updating the reviewed input.
        options += ['npm', 'ci', '--ignore-scripts', '--legacy-peer-deps', '--no-audit',
                    '--no-fund', '--fetch-retries=1', '--omit=optional']
    else:
        options += ['npm', 'install', '--ignore-scripts', '--legacy-peer-deps', '--no-audit',
                    '--no-fund', '--fetch-retries=1', '--omit=optional']
    with (WORK/(key+'.log')).open('w') as log:
        try:
            rc = subprocess.run(sandbox(options, True), stdout=log, stderr=log, timeout=400).returncode
        except subprocess.TimeoutExpired:
            rc = 124
    if rc == 0 and lock_digest and hashlib.sha256(frozen_npm_lock.read_bytes()).hexdigest() != lock_digest:
        raise ValueError('npm ci modified the frozen package-lock.json')
    if os.environ.get('BRANCHLENS_PRIVILEGED_SANDBOX') == '1':
        subprocess.run(['sudo', 'chown', '-R', f'{os.getuid()}:{os.getgid()}', str(folder)], check=True)
    if rc == 0 and (folder/'node_modules').is_dir():
        (folder/'success').touch()
    print('install', key[:8], rc, flush=True)
    return rc


def install_reference(key):
    """Require a usable install before comparing the frozen compiler outputs."""
    folder = WORK/'installs'/key
    log = WORK / f"{key}.log"
    rc = install(key)
    if rc:
        reason = 'timeout (exit 124)' if rc == 124 else f'exit {rc}'
        raise RuntimeError(f'Dependency install failed for {key}: {reason}. See {log}')
    if not (folder/'success').is_file() or not (folder/'node_modules').is_dir():
        raise RuntimeError(f'Incomplete dependency install for {key}: missing success marker or '
                           f'node_modules. See {log}. Retry with a clean tsc-work directory.')


def compile_snapshot(pair):
    sha, key = pair
    folder = WORK/'installs'/key
    if not (folder/'success').exists():
        return
    options = ['--ro-bind', str(WORK/'source'/sha), '/work',
               '--ro-bind', str(folder/'node_modules'), '/work/node_modules',
               '--ro-bind', str(HERE.parents[1]/'vendor/node_modules/typescript'), '/compiler',
               '--chdir', '/work', 'node', '/compiler/bin/tsc', '--noEmit', '--pretty', 'false',
               '--project', 'tsconfig.json']
    # Incremental projects can write build metadata even with --noEmit.
    if re.search(r'"(incremental|composite)"\s*:\s*true', (WORK/'source'/sha/'tsconfig.json').read_text()):
        options += ['--tsBuildInfoFile', '/tmp/tsconfig.tsbuildinfo']
    with (WORK/(sha+'.txt')).open('w') as log:
        try:
            rc = subprocess.run(sandbox(options, False), stdout=log, stderr=log, timeout=180).returncode
        except subprocess.TimeoutExpired:
            rc = 124
    (WORK/(sha+'.rc')).write_text(str(rc))
    print('tsc', sha[:8], rc, flush=True)


if __name__ == '__main__':
    mapping = prepare()
    stage_reference_locks(mapping)
    with ThreadPoolExecutor(5) as pool:
        list(pool.map(install_reference, dict.fromkeys(mapping.values())))
    verify_frozen_locks(mapping, 'after dependency installation')
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(compile_snapshot, mapping.items()))
    verify_frozen_locks(mapping, 'after compiler replay')
