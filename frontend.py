"""Resolve repository-local frontend dependencies using Git tree paths."""
import json
import posixpath
import subprocess
from analysis_process import analysis_environment, node_command
from pathlib import Path
from review import git

SUFFIXES = ('.ts', '.tsx', '.mts', '.cts', '.js', '.jsx', '.mjs', '.cjs')
ADAPTER = Path(__file__).with_name('frontend.cjs')


def index(repo, entries, files, db, warnings):
    pending = {}

    def flush():
        if not pending:
            return
        batch = [{'path': paths[0], 'source': git(repo, 'cat-file', 'blob', oid).decode('utf-8-sig', 'replace')}
                 for (_, oid), paths in pending.items()]
        result = subprocess.run(node_command(ADAPTER), input=json.dumps(batch), text=True,
                                capture_output=True, check=True, timeout=60, env=analysis_environment())
        for ((key, _), paths), facts in zip(pending.items(), json.loads(result.stdout), strict=True):
            db.execute('insert or ignore into cache values(?,?)', (key, json.dumps(facts)))
            for path in paths:
                files[path] = facts
                if facts is None:
                    warnings.append(path)
        pending.clear()

    for path, oid in entries:
        key = 'frontend6:' + posixpath.splitext(path)[1] + ':' + oid
        row = db.execute('select data from cache where key=?', (key,)).fetchone()
        if row:
            files[path] = json.loads(row[0])
            if files[path] is None:
                warnings.append(path)
        else:
            pending.setdefault((key, oid), []).append(path)
            if len(pending) >= 16:
                flush()
    flush()


def resolve(path, spec, files, configs=None):
    if not spec.startswith(('./', '../')):
        return None
    target = posixpath.normpath(posixpath.join(posixpath.dirname(path), spec))
    if target in files:
        return target
    manifest = (configs or {}).get(target+'/package.json')
    if manifest:
        try:
            package=json.loads(manifest)
            main=package.get('main') if isinstance(package,dict) else None
            if isinstance(main,str):
                candidate=resolve(target+'/_entry','./'+main,files)
                if candidate:
                    return candidate
        except ValueError:
            pass
    stem, suffix = posixpath.splitext(target)
    substitutions = {'.js': ('.ts', '.tsx'), '.mjs': ('.mts',), '.cjs': ('.cts',), '.jsx': ('.tsx',)}
    if suffix:
        candidates = [stem + ext for ext in substitutions.get(suffix, ())]
    else:
        candidates = [target + ext for ext in SUFFIXES] + [target + '/index' + ext for ext in SUFFIXES]
    return next((p for p in candidates if p in files), None)


def configured_targets(files, configs):
    requests = [(path,spec,kind) for path,facts in files.items() if facts
                for spec,_,kind,_ in facts.get('modules',[]) if not spec.startswith(('./','../'))]
    if not requests or not configs:
        return {}
    payload = dict(files=list(files), configs=configs, imports=requests)
    result = subprocess.run(node_command('resolve.cjs'),
                            input=json.dumps(payload),text=True,capture_output=True,check=True,timeout=60, env=analysis_environment())
    return dict(zip(requests,json.loads(result.stdout),strict=True))


def link(files, edges, configs):
    module_bindings = {}
    configured = configured_targets(files, configs)
    for path, facts in files.items():
        if not facts or 'modules' not in facts:
            continue
        bindings = {}
        for spec, line, kind, aliases in facts['modules']:
            target = resolve(path, spec, files, configs) or configured.get((path,spec,kind))
            if target and target != path:
                edges[target].append((path, line, kind))
                for local, exported in aliases if kind!='re-exports' else []:
                    module_bindings[path,local] = target
                    bindings[local] = (target, exported)
        for local, member, line in facts['invokes']:
            if local not in bindings:
                continue
            target, exported = bindings[local]
            symbol = (member or 'default') if exported == '*' else exported if not member else None
            if symbol and symbol in (files[target] or {}).get('definitions', {}):
                edges[target].append((path, line, 'likely reference to ' + symbol))

    from framework import apply
    apply(files,configs,edges,module_bindings)

def is_test(path):
    name = posixpath.basename(path)
    return path.endswith(SUFFIXES) and ('.test.' in name or '.spec.' in name or '__tests__' in path.split('/') or 'test' in path.split('/') or name.startswith('test-') or name.rsplit('.',1)[0]=='test')
