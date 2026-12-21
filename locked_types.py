"""Only the bounded registry client runs outside the offline Action containers."""
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
import re
import subprocess
import sys
import tarfile
import urllib.request

MAX_BUNDLE = 48_000_000
MAX_ARCHIVE = 12_000_000
GROUPS = ('dependencies', 'devDependencies', 'optionalDependencies')


def url(pin):
    name, version, integrity = pin
    if (len(name) > 214 or len(version) > 128 or
            not re.fullmatch(r'(?:@[a-z0-9][a-z0-9._-]*/)?[a-z0-9][a-z0-9._-]*', name) or
            not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+(?:-[a-zA-Z0-9.-]+)?(?:\+[a-zA-Z0-9.-]+)?', version) or
            not re.fullmatch(r'sha512-[a-zA-Z0-9+/]{86}==', integrity)):
        raise ValueError('Invalid registry coordinate')
    return f"https://registry.npmjs.org/{name}/-/{name.split('/')[-1]}-{version}.tgz"


def verify(data, pin):
    if len(data) > MAX_ARCHIVE or pin[2] != 'sha512-' + base64.b64encode(hashlib.sha512(data).digest()).decode():
        raise ValueError('Invalid package bytes')


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError('Unexpected registry redirect')


def download(pin):
    client = urllib.request.build_opener(NoRedirect)
    for attempt in range(3):
        try:
            with client.open(url(pin), timeout=12) as response:
                data = response.read(MAX_ARCHIVE + 1)
            verify(data, pin)
            return data
        except OSError:
            if attempt == 2:
                raise


def fetch_bundle(pins):
    if not isinstance(pins, list) or len(pins) > 160:
        raise ValueError('Invalid plan')
    for pin in pins:
        url(pin)
    output = bytearray()
    with ThreadPoolExecutor(6) as pool:
        for start in range(0, len(pins), 6):
            for data in pool.map(download, pins[start:start+6]):
                if len(output) + len(data) + 4 > MAX_BUNDLE:
                    raise ValueError('Bundle too large')
                output.extend(len(data).to_bytes(4, 'big'))
                output.extend(data)
    return bytes(output)


class Layout(list):
    """Unique network requests plus all installation paths for each archive."""
    def __init__(self, paths, complete=True):
        self.locations = {}
        for path, pin in paths.items():
            self.locations.setdefault(pin, []).append(path)
        self.scope = 'full' if complete else 'bounded'
        super().__init__(sorted(self.locations))


class GraphLimit(ValueError):
    pass


def graph(lock, pnpm, roots, imported=()):
    """Walk resolved lock edges. Keep nested versions distinct and stop cycles."""
    packages = lock['packages']
    paths, refs = {}, {}
    queue = []

    def place(path, name, ref):
        if path in paths:
            return
        if len(paths) >= 512 or len(path) > 2048:
            raise GraphLimit('Dependency layout exceeds limits')
        if pnpm:
            version = ref.split('(', 1)[0]
            record = packages[name+'@'+version]['resolution']
            if set(record) != {'integrity'}:
                raise ValueError('Non-registry resolution')
        else:
            record = packages[path]
            version = record['version']
        pin = name, version, record['integrity']
        canonical = url(pin)
        if not pnpm and (record.get('link') or record['resolved'] != canonical):
            raise ValueError('Non-registry dependency')
        paths[path] = pin
        refs[path] = ref
        if len(set(paths.values())) > 80:
            raise GraphLimit('Package transfer budget exceeded')
        queue.append((path, name))

    for name, ref in roots.items():
        place('node_modules/'+name, name, ref)
    for path, parent in queue:
        record = (lock['snapshots'][parent+'@'+refs[path]] if pnpm else packages[path])
        optional = record.get('optionalDependencies', {})
        edges = {**record.get('dependencies', {}), **optional}
        if not pnpm:
            for name, spec in record.get('peerDependencies', {}).items():
                if not record.get('peerDependenciesMeta', {}).get(name, {}).get('optional'):
                    edges.setdefault(name, spec)
        for name, ref in edges.items():
            # Walk ancestors in Node lookup order. pnpm peer suffixes distinguish
            # two instances of the same archive with different dependency sets.
            prefix = path
            while True:
                target = (prefix+'/' if prefix else '')+'node_modules/'+name
                if target in (paths if pnpm else packages):
                    break
                if not prefix:
                    target = None
                    break
                prefix = prefix.rpartition('/node_modules/')[0]
            if pnpm:
                if target is None and name in optional:
                    version = ref.split('(', 1)[0]
                    package_key = name+'@'+version
                    snapshot_key = name+'@'+ref
                    # pnpm may omit platform-specific optional packages entirely.
                    # Skip only a wholly absent optional edge; a half-present lock
                    # entry is malformed and must remain an analysis gap.
                    if package_key not in packages and snapshot_key not in lock['snapshots']:
                        if name in imported:
                            raise ValueError('Imported optional dependency absent from pnpm lock')
                        continue
                    if package_key not in packages or snapshot_key not in lock['snapshots']:
                        raise ValueError('Incomplete optional dependency lock entry')
                if target is None or refs[target] != ref:
                    place(path+'/node_modules/'+name, name, ref)
            elif target is not None:
                place(target, name, None)
            elif name not in optional:
                raise ValueError('Dependency absent from npm lock')
    return Layout(paths)


def plan(manifest, npm, pnpm, imported):
    if manifest.get('workspaces') or (npm and pnpm):
        raise ValueError('Ambiguous dependency layout')
    if not npm and not pnpm:
        if any(manifest.get(key) for key in GROUPS):
            raise ValueError("Missing lockfile")
        return []
    if pnpm:
        import yaml
        lock = yaml.safe_load(pnpm)
        if str(lock['lockfileVersion']) != '9.0' or set(lock['importers']) != {'.'}:
            raise ValueError('Unsupported pnpm layout')
        root = lock['importers']['.']
    else:
        lock = json.loads(npm)
        if lock['lockfileVersion'] not in (2, 3):
            raise ValueError('Unsupported npm lock')
        root = lock['packages']['']
    roots = {}
    for group in GROUPS:
        expected = manifest.get(group, {})
        locked = root.get(group, {})
        if set(expected) != set(locked):
            raise ValueError('Stale lock')
        for name, spec in expected.items():
            entry = locked[name]
            if (entry['specifier'] if pnpm else entry) != spec or re.search(r'[:/\\]', spec):
                raise ValueError('Unsupported dependency specifier')
            roots[name] = entry['version'] if pnpm else None
    try:
        return graph(lock, pnpm, roots, imported)
    except GraphLimit:
        # Do not weaken the network or expansion limits for large dev toolchains.
        # Try every dependency of the imported packages and ambient types.
        selected = {name: ref for name, ref in roots.items()
                    if name in imported or name.startswith('@types/') or 'tsconfig' in name}
        if selected:
            try:
                subset = graph(lock, pnpm, selected, imported)
                subset.scope = 'imported'
                return subset
            except GraphLimit:
                pass
        return bounded_plan(lock, pnpm, roots, imported)


def bounded_plan(lock, pnpm, roots, imported):
    # Compatibility path for projects whose imported dev dependencies alone
    # exceed the transfer limit. The artifact reports the narrower scope.
    packages = lock['packages']
    refs = {}
    pins = {}

    def add(name, ref):
        if pnpm:
            version = ref.split('(', 1)[0]
            record = packages[name+'@'+version]['resolution']
            if set(record) != {'integrity'}:
                raise ValueError('Non-registry package')
        else:
            record = packages['node_modules/'+name]
            version = record['version']
        pin = (name, version, record['integrity'])
        canonical = url(pin)
        if not pnpm and (record.get('link') or record['resolved'] != canonical):
            raise ValueError('Unexpected npm source')
        resolved = ref if pnpm else version
        if refs.setdefault(name, resolved) != resolved:
            raise ValueError('Conflicting versions')
        pins[name] = pin
        if len(pins) > 80:
            raise ValueError('Too many packages')

    for name, ref in roots.items():
        add(name, ref)
    direct = imported & pins.keys()
    todo = list(direct)
    seen = set()
    while todo:
        parent = todo.pop()
        if parent in seen:
            continue
        seen.add(parent)
        package = (lock['snapshots'][parent+'@'+refs[parent]] if pnpm
                   else packages['node_modules/'+parent])
        for name, ref in package.get('dependencies', {}).items():
            if parent not in direct and not name.startswith('@types/'):
                continue
            if not pnpm and 'node_modules/'+parent+'/node_modules/'+name in packages:
                raise ValueError('Nested dependency')
            add(name, ref)
            todo.append(name)
    return Layout({'node_modules/'+n: pin for n, pin in pins.items()}, complete=False)


def root_files(repo, sha):
    from review import git
    from trusted_snapshot import LOCKS
    names = ('package.json', 'package-lock.json', 'pnpm-lock.yaml')
    files = {}
    for entry in git(repo, 'ls-tree', '-lz', sha, '--', 'package.json', *LOCKS).split(b'\0'):
        if not entry:
            continue
        meta, path = entry.split(b'\t')
        mode, kind, oid, size = meta.split()
        if path.decode() not in names or mode not in (b'100644', b'100755') or int(size) > 2_000_000:
            raise ValueError('Unsupported lock or manifest')
        files[path.decode()] = git(repo, 'cat-file', 'blob', oid.decode())
    return files


def revision(repo, sha):
    from review import git
    files = root_files(repo, sha)
    pattern = r"""(from[[:space:]]+|import[[:space:]]*[(]?|require[(])['"](@[a-z0-9._-]+/)?[a-z0-9._-]+"""
    try:
        matches = git(repo, 'grep', '-IhoE', pattern, sha, '--', '*.ts', '*.tsx', '*.mts', '*.cts')
    except subprocess.CalledProcessError as exc:
        if exc.returncode != 1:
            raise
        matches = b''
    imported = {re.split(r"""['"]""", line)[-1] for line in matches.decode().splitlines()}
    return plan(json.loads(files.get('package.json', '{}')), files.get('package-lock.json'),
                files.get('pnpm-lock.yaml'), imported)


def plans(repo, base, head):
    result = {}
    for sha in (base, head):
        try:
            result[sha] = revision(repo, sha)
        except Exception:
            result[sha] = None
    return result


def requests_for(revisions):
    if None in revisions.values():
        return []
    return sorted({pin for pins in revisions.values() for pin in pins})


if __name__ == '__main__':
    sys.stdout.buffer.write(fetch_bundle(json.loads(sys.stdin.buffer.read(65537))))


def declarations(data, pin):
    verify(data, pin)
    files = {}
    total = 0
    with tarfile.open(fileobj=io.BytesIO(data), mode='r|gz') as archive:
        for i, member in enumerate(archive):
            if i >= 20000 or member.offset_data + member.size > 96_000_000:
                raise ValueError('Package expansion limit')
            if not member.isfile():
                continue
            parts = member.name.split('/')
            if (len(parts) < 2 or parts[0] == '.' or parts[-1] == '.' or
                    '\\' in member.name or any(p in ('', '..', 'node_modules') for p in parts)):
                raise ValueError('Invalid package path')
            path = '/'.join(p for p in parts[1:] if p != '.')
            name = parts[-1]
            if not (name.endswith(('.d.ts', '.d.mts', '.d.cts')) or name == 'package.json'
                    or name.startswith('tsconfig.') and name.endswith('.json')):
                continue
            total += member.size
            limit = 2_000_000 if name.endswith('.json') else 3_000_000
            if path in files or member.size > limit or total > 32_000_000 or member.size < 0:
                raise ValueError('Invalid declaration')
            content = archive.extractfile(member).read()
            content.decode('utf8')
            files[path] = content
    metadata = json.loads(files['package.json'])
    if (metadata['name'], metadata['version']) != pin[:2]:
        raise ValueError('Package identity mismatch')
    return files


def materialize(revisions, bundle, root):
    stream = io.BytesIO(bundle)
    totals = {sha: [0, 0] for sha in revisions}
    for pin in requests_for(revisions):
        size = int.from_bytes(stream.read(4), 'big')
        if not 0 < size <= MAX_ARCHIVE:
            raise ValueError('Missing archive')
        files = declarations(stream.read(size), pin)
        for sha, pins in revisions.items():
            if pin not in pins:
                continue
            for location in pins.locations[pin]:
                counts = totals[sha]
                counts[0] += len(files)
                counts[1] += sum(map(len, files.values()))
                if counts[0] > 10000 or counts[1] > 32_000_000:
                    raise ValueError('Dependency snapshot too large')
                for name, data in files.items():
                    target = root / sha / location / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with target.open('xb') as output:
                        output.write(data)
    if stream.read(1):
        raise ValueError('Extra package bytes')


def approved_pair(repo, base, head, directory):
    from trusted_snapshot import read
    files, keys = {}, {}
    for sha in {base, head}:
        inputs = root_files(repo, sha)
        manifest = inputs.pop('package.json')
        if len(inputs) > 1:
            raise ValueError('Ambiguous root locks')
        keys[sha], files[sha] = read(directory, manifest, next(iter(inputs.items()), None))
    return files, dict(base_manifest=keys[base], head_manifest=keys[head])


def analyze_locked(repo, base, head, bundle, root, *, snapshots=None, offline=False):
    from trusted_snapshot import DIRECTORY
    from symbol_core import analyze_core
    revisions = dict.fromkeys((base, head)) if offline else plans(repo, base, head)
    approved, provenance = None, {}
    status = 'unavailable'
    directory = snapshots or DIRECTORY
    if not bundle:
        try:
            approved, provenance = approved_pair(repo, base, head, directory)
            status = 'snapshot'
        except (ValueError, TypeError, OSError, EOFError, AttributeError, KeyError):
            pass
    if approved is None and None not in revisions.values():
        try:
            materialize(revisions, bundle, root)
            status = 'direct' if any(revisions.values()) else 'no-dependencies'
            if status == 'direct':
                provenance['graph'] = {side: pins.scope if pins else 'empty'
                                       for side, pins in [('base', revisions[base]), ('head', revisions[head])]}
        except Exception:
            pass  # Discard the entire partial snapshot.
    report = analyze_core(repo, base, head, revision_types=root if status == 'direct' else None,
                          approved=approved)
    report['dependency_preparation'] = dict(status=status, base=len(revisions[base] or []),
                                            head=len(revisions[head] or []), **provenance)
    if status == 'unavailable':
        report['analysis_gaps'].append('Could not verify dependency declarations for both revisions')
        report['incomplete'] = True
        if not report['findings'] and not report.get('compiler_diagnostics'):
            report['decision'] = 'incomplete'
    return report
