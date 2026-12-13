"""Transport only. Never invoke Git or decode pack data on the control plane."""
import base64
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import selectors
import subprocess
import sys
import tempfile
import time

PACK_LIMIT = 64 * 1024 * 1024
HEADER_LIMIT = 65536
OUTPUT_LIMIT = 8 * 1024 * 1024
ENV = {'PATH': '/usr/bin:/bin', 'HOME': '/nonexistent'}


def fetch_request(base, head):
    def packet(line):
        data = (line + '\n').encode('ascii')
        return f'{len(data)+4:04x}'.encode() + data

    for sha in (base, head):
        if not re.fullmatch('[a-f0-9]{40}', sha):
            raise ValueError('Invalid commit')
    return (packet('command=fetch') + b'0001' + packet('no-progress') +
            packet('ofs-delta') + packet('want ' + base) + packet('want ' + head) +
            packet('done') + b'0000')


def download(repo, base, head, token):
    if not re.fullmatch(r'[\w.-]+/[\w.-]+', repo, re.ASCII) or set(repo.split('/')) & {'.', '..'}:
        raise ValueError('Invalid repository')
    auth = base64.b64encode(('x-access-token:' + token).encode()).decode()
    conn = http.client.HTTPSConnection('github.com', timeout=25)
    try:
        conn.request('POST', '/' + repo + '.git/git-upload-pack', fetch_request(base, head), {
            'Git-Protocol': 'version=2', 'Authorization': 'Basic ' + auth,
            'Content-Type': 'application/x-git-upload-pack-request',
            'Accept': 'application/x-git-upload-pack-result', 'User-Agent': 'git/2.43.0'})
        response = conn.getresponse()
        if response.status != 200 or response.getheader('Content-Type') != 'application/x-git-upload-pack-result':
            raise ValueError('GitHub transfer failed')
        data = response.read(PACK_LIMIT + 1)
        if not data or len(data) > PACK_LIMIT:
            raise ValueError('Invalid transfer size')
        return data
    finally:
        conn.close()


def exchange(command, data, seconds, limit=OUTPUT_LIMIT):
    # A private, unlinked input file prevents pipe deadlock. Never log stderr.
    end = time.monotonic() + seconds
    with tempfile.TemporaryFile() as source, selectors.DefaultSelector() as events:
        source.write(data)
        source.seek(0)
        with subprocess.Popen(command, stdin=source, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, env=ENV) as proc:
            try:
                events.register(proc.stdout, selectors.EVENT_READ)
                result = bytearray()
                while True:
                    remaining = end - time.monotonic()
                    if remaining <= 0 or not events.select(remaining):
                        raise TimeoutError('Job deadline exceeded')
                    chunk = os.read(proc.stdout.fileno(), 65536)
                    if not chunk:
                        break
                    result.extend(chunk)
                    if len(result) > limit:
                        raise ValueError('Job output too large')
                if proc.wait(timeout=max(0, end - time.monotonic())):
                    raise RuntimeError('Isolated operation failed')
                return result
            finally:
                if proc.poll() is None:
                    proc.kill()


def payload(repo, base, head, token, config=None):
    header = json.dumps(dict(base=base, head=head, config=config)).encode() + b'\n'
    if len(header) > HEADER_LIMIT:
        raise ValueError('Configuration too large')
    # The credential exists only in the HTTPS transfer process and its caller.
    request = json.dumps([repo, base, head, token]).encode()
    return header + exchange([sys.executable, '-I', str(Path(__file__).resolve()), 'download'],
                             request, 60, PACK_LIMIT)


def remote_command():
    host = os.environ['BRANCHLENS_JOB_HOST']
    if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9.-]*', host):
        raise ValueError('Invalid execution host')
    key, hosts = (os.environ[k] for k in ('BRANCHLENS_JOB_KEY', 'BRANCHLENS_JOB_KNOWN_HOSTS'))
    for path in (key, hosts):
        if not re.fullmatch(r'/[a-zA-Z0-9._/-]+', path) or not Path(path).is_file():
            raise ValueError('Missing execution identity or host pin')
    return ['/usr/bin/ssh', '-F', '/dev/null', '-T', '-i', key, '-oBatchMode=yes',
            '-oIdentitiesOnly=yes', '-oStrictHostKeyChecking=yes', '-oGlobalKnownHostsFile=/dev/null',
            '-oUserKnownHostsFile=' + hosts, '-oClearAllForwardings=yes', '-oForwardAgent=no',
            '-oConnectTimeout=10', 'branchlens@' + host, 'review']


def hosted_review(repo, base, head, token, config):
    command = remote_command()
    report = json.loads(exchange(command, payload(repo, base, head, token, config), 285))
    if report['head'] != head or not re.fullmatch('[a-f0-9]{40}', report['base']):
        raise ValueError('Unexpected revision')
    from risk_gate import evaluate
    report['risk_gate'] = evaluate(report, config)
    return report


def action_review(data, image, *, prepare=False, snapshots=False):
    if snapshots:
        return json.loads(container(data, image, action=True, stage='snapshots'))
    if not prepare:
        return json.loads(container(data, image, action=True))
    bundle = b''
    try:
        plan = container(data, image, action=True, stage='plan')
        if plan != b'[]':
            client = Path(__file__).resolve().with_name('locked_types.py')
            bundle = exchange([sys.executable, '-I', str(client)], plan, 120, 48_000_000)
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired):
        pass  # Offline review will record unavailable declarations.
    framed = len(bundle).to_bytes(4, 'big') + bundle + data
    return json.loads(container(framed, image, action=True, stage='prepared'))


def container(data, image, *, action=False, stage='review'):
    if stage != 'review' and (not action or stage not in ('plan', 'prepared', 'snapshots')):
        raise ValueError('Invalid review stage')
    if not re.fullmatch('sha256:[a-f0-9]{64}', image):
        raise ValueError('Expected immutable local image ID')
    name = 'branchlens-' + secrets.token_hex(16)
    command = ['docker', 'run', '--name', name, '--rm', '-i', '--pull=never',
               '--runtime=' + ('runc' if action else 'runsc'), '--network=none',
               '--read-only', '--cap-drop=ALL', '--security-opt=no-new-privileges',
               '--user=1000:1000', '--memory=1536m', '--memory-swap=1536m',
               '--pids-limit=128', '--cpus=2', '--no-healthcheck', '--log-driver=none',
               '--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=384m', '--entrypoint=/usr/bin/timeout',
               image, '-s', 'KILL', '60' if stage == 'plan' else '240', 'python', '-I', '/app/isolated_review.py', stage]
    try:
        if stage == 'plan':
            return exchange(command, data, 75, 65536)
        return exchange(command, data, 255)
    finally:
        subprocess.run(['docker', 'rm', '-f', name], env=ENV, timeout=10,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def broker(image):
    import fcntl
    import signal
    # Forced SSH command on a dedicated host. One job at a time.
    with open('/run/branchlens/job.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        signal.alarm(15)
        data = sys.stdin.buffer.read(PACK_LIMIT + HEADER_LIMIT + 1)
        signal.alarm(0)
        if len(data) > PACK_LIMIT + HEADER_LIMIT:
            raise ValueError('Oversized job')
        sys.stdout.buffer.write(container(data, image))


if __name__ == '__main__':
    if sys.argv[1] == 'download':
        sys.stdout.buffer.write(download(*json.load(sys.stdin)))
    elif sys.argv[1] == 'broker':
        broker(sys.argv[2])
    else:
        sys.exit(2)
