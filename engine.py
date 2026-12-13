"""Evidence-based Python PR analysis. Never imports reviewed code."""
import ast
from collections import defaultdict, deque
from fnmatch import fnmatchcase
import hashlib
import json
from pathlib import PurePosixPath as Path
import re
import subprocess
from symbol_core import analyze_core, AnalysisLimitExceeded
from review import git
import frontend
import go_support
import contracts
from precision import filter_graph,shadowed_calls


def parse(blob):
    tree = ast.parse(blob)
    facts = dict(imports=[], calls=[], definitions={}, routes=[], config=[], http=[], unresolved=[], required={}, call_arguments={})
    for node in tree.body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if hasattr(node,'args') and not node.decorator_list:
                positional=node.args.posonlyargs + node.args.args
                facts['required'][node.name]=len(positional)-len(node.args.defaults)
            signature = ast.dump(node.args) if hasattr(node, 'args') else 'class'
            facts['definitions'][node.name] = [signature, node.lineno, node.end_lineno]
            if isinstance(node,ast.ClassDef):
                for child in node.body:
                    if isinstance(child,(ast.FunctionDef,ast.AsyncFunctionDef)):
                        facts['definitions'][node.name+'.'+child.name]=[ast.dump(child.args),child.lineno,child.end_lineno]
    shadowed=shadowed_calls(tree)
    decorators = {id(dec) for obj in ast.walk(tree) for dec in getattr(obj,'decorator_list',[])}
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                facts['imports'].append([getattr(node,'module',None), getattr(node,'level',0), alias.name, alias.asname, node.lineno, isinstance(node,ast.ImportFrom)])
        if not isinstance(node, ast.Call):
            continue
        name = ast.unparse(node.func)[:200]
        value = node.args[0].value if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value,str) else None
        if name in ('__import__','import_module','importlib.import_module'):
            facts['unresolved'].append([node.lineno,'Runtime module import'])
        if id(node) in shadowed:
            continue
        facts['calls'].append([name, node.lineno])
        if not node.keywords and not any(isinstance(arg,ast.Starred) for arg in node.args):
            facts['call_arguments'].setdefault(str(node.lineno),[]).append([name,len(node.args)])
        if id(node) in decorators and value and name.endswith(('.get','.post','.put','.delete','.patch','.route')) and value.startswith('/'):
            facts['routes'].append([name,value,node.lineno])
        if value and name in ('open','Path','pathlib.Path'):
            facts['config'].append([value,node.lineno])
        if value and value.startswith(('http://','https://')) and name.rsplit('.',1)[-1] in ('get','post','put','delete','patch'):
            facts['http'].append([name,value,node.lineno])
    return facts


def snapshot(repo, rev, config, db):
    files = {}
    modules = {}
    warnings = []
    frontend_entries = []
    configs = {}
    source_text = {}
    total=0
    entries=git(repo,'ls-tree','-rlz',rev).split(b'\0')
    if len(entries)>100001: raise AnalysisLimitExceeded('Repository tree exceeds entry limit')
    for entry in entries:
        if not entry:
            continue
        meta, raw = entry.split(b'\t',1)
        mode, kind, oid, size = meta.split()
        path = raw.decode('utf-8','replace')
        if kind != b'blob' or any(fnmatchcase(path,g) for g in config['ignore']):
            continue
        total+=min(int(size),524288)
        if total>64_000_000: raise AnalysisLimitExceeded('Legacy snapshot exceeds resource limit')
        files[path] = None
        if mode != b'120000' and (path.endswith('.json') or Path(path).name=='go.mod') and int(size)<=524288:
            configs[path]=git(repo,'cat-file','blob',oid.decode()).decode('utf-8-sig','replace')
        if mode == b'120000':
            continue
        if path.endswith(('.go', '.sql', '.yaml', '.yml')) or Path(path).name.lower() in ('openapi.json','swagger.json'):
            if int(size)<=524288:
                source_text[path]=git(repo,'cat-file','blob',oid.decode()).decode('utf-8-sig','replace')
        if not path.endswith(('.py', *frontend.SUFFIXES, *go_support.SUFFIXES)):
            continue
        if int(size)>524288:
            warnings.append(path)
            continue
        if path.endswith(go_support.SUFFIXES):
            key = 'go2:'+oid.decode()
            cached = db.execute('select data from cache where key=?',(key,)).fetchone()
            if cached: facts=json.loads(cached[0])
            else:
                facts=go_support.parse(git(repo,'cat-file','blob',oid.decode()))
                db.execute('insert or ignore into cache values(?,?)',(key,json.dumps(facts)))
            files[path]=facts
            continue
        if path.endswith(frontend.SUFFIXES):
            frontend_entries.append((path, oid.decode()))
            continue
        key = 'ast6:'+oid.decode()
        cached = db.execute('select data from cache where key=?',(key,)).fetchone()
        if cached:
            facts = json.loads(cached[0])
        else:
            try:
                facts = parse(git(repo,'cat-file','blob',oid.decode()))
            except (SyntaxError, ValueError, RecursionError, UnicodeError):
                facts = None
            db.execute('insert or ignore into cache values(?,?)',(key,json.dumps(facts)))
        if facts is None:
            warnings.append(path)
            continue
        files[path] = facts
        module = path.removeprefix('src/').removesuffix('.py').replace('/','.').removesuffix('.__init__')
        modules[module] = path
    frontend.index(repo, frontend_entries, files, db, warnings)
    edges = defaultdict(list)
    graph_key=hashlib.sha256(json.dumps([rev,config],sort_keys=True).encode()).hexdigest()
    db.execute('create table if not exists graph_cache_v5(key text primary key, data text)')
    cached=db.execute('select data from graph_cache_v5 where key=?',(graph_key,)).fetchone()
    if cached:
        cached_edges,cached_routes=json.loads(cached[0])
        edges.update(cached_edges)
        for path,routes in cached_routes.items():
            files[path]["routes"]=routes
        return files,edges,warnings
    frontend.link(files, edges, configs)
    go_root, go_module = go_support.module_path(configs)
    go_modules = {}
    for path, facts in files.items():
        if facts and path.endswith('.go') and go_module:
            relative = path[len(go_root)+1:] if go_root and path.startswith(go_root+'/') else path
            directory = relative.rsplit('/',1)[0] if '/' in relative else ''
            go_modules.setdefault(go_module + (('/'+directory) if directory else ''), []).append(path)
    for path, facts in files.items():
        if not facts or not path.endswith('.go'): continue
        for _,_,spec,alias,line,_ in facts.get('imports',[]):
            targets=go_modules.get(spec,[])
            for target in targets:
                if target!=path: edges[target].append((path,line,'Go package import'))
    go_packages=defaultdict(list)
    for p,f in files.items():
        if p.endswith('.go') and f:go_packages[(Path(p).parent,f.get('package'))].append(p)
    for path,facts in files.items():
        if not facts or not path.endswith('.go'):continue
        aliases={alias or spec.rsplit('/',1)[-1]:go_modules.get(spec,[]) for _,_,spec,alias,_,_ in facts['imports']}
        for call,line in facts['calls']:
            root,dot,member=call.partition('.')
            targets=aliases.get(root,[]) if dot else go_packages[(Path(path).parent,facts.get('package'))]
            for target in targets:
                if target!=path and (member if dot else root) in files[target]['definitions']:
                    edges[target].append((path,line,'likely reference to '+(member if dot else root)))
    for module,path in modules.items():
        facts = files[path]
        aliases = {}
        for origin,level,name,alias,line,is_from in facts['imports']:
            package = module.split('.') if path.endswith('/__init__.py') else module.split('.')[:-1]
            prefix = package[:len(package)-level+1] if level and level <= len(package) else []
            base = '.'.join(filter(None,[*prefix,origin]))
            full = '.'.join(filter(None,[base,name])) if is_from else name
            for dependency in {base,full}.intersection(modules):
                if modules[dependency]!=path:
                    edges[modules[dependency]].append((path,line,'imports'))
            aliases[alias or (name if is_from else name.split('.')[0])] = full if alias or is_from else name.split('.')[0]
        for symbol,line in facts['calls']:
            root,_,tail = symbol.partition('.')
            resolved = '.'.join(filter(None,[aliases.get(root,''),tail]))
            owner,_,member = resolved.rpartition('.')
            target = modules.get(owner)
            if root in aliases and target and target!=path and member in files[target]['definitions']:
                edges[target].append((path,line,'references '+member))
        for value,line in facts['config']:
            if value in files and value!=path:
                edges[value].append((path,line,'references literal path'))
    from urllib.parse import urlsplit
    routes = defaultdict(list)
    for path,facts in files.items():
        if facts:
            for method,route,line in facts['routes']:
                routes[(method.rsplit('.',1)[-1].upper(),route)].append(path)
    for caller,facts in files.items():
        for name,url,line in (facts or {}).get('http',[]):
            try:
                parts=urlsplit(url)
            except ValueError:
                continue
            service=config.get('service_hosts',{}).get(parts.netloc)
            pattern=config['services'].get(service)
            if pattern:
                for target in routes[(name.rsplit('.',1)[-1].upper(),parts.path)]:
                    if target!=caller and fnmatchcase(target,pattern):
                        edges[target].append((caller,line,'likely HTTP consumer of'))
    for source,target in config.get('exclude_edges',[]):
        edges[target] = [edge for edge in edges[target] if edge[0]!=source]
    db.execute('insert or ignore into graph_cache_v5 values(?,?)',(graph_key,json.dumps([edges,{p:f["routes"] for p,f in files.items() if f and "framework" in f and f["routes"]}])))
    return files, edges, warnings


def walk(seeds, edges):
    found = {}
    seen = set(seeds)
    queue = deque((p,[]) for p in sorted(seen))
    while queue:
        target,chain = queue.popleft()
        for caller,line,kind in sorted(edges[target],key=lambda e:(e[0],e[2]=='imports',e[1])):
            if caller in seen:
                continue
            seen.add(caller)
            found[caller] = [[caller,line,kind,target],*chain]
            queue.append((caller,found[caller]))
    return found


def _revision_text(repo, rev, changed_paths=None, changes=False):
    """Read bounded API/migration text directly from a Git revision."""
    result={}
    total=0
    entries=git(repo,'ls-tree','-rlz',rev).split(b'\0')
    if len(entries)>100001: raise AnalysisLimitExceeded('Repository tree exceeds entry limit')
    for entry in entries:
        if not entry: continue
        meta,raw=entry.split(b'\t',1)
        mode,kind,oid,size=meta.split()
        if kind!=b'blob' or mode==b'120000' or int(size)>524288: continue
        path=raw.decode('utf-8','replace')
        if path.endswith(('.sql','.yaml','.yml','.py','.go','.js','.jsx','.ts','.tsx','.mjs','.cjs','.java','.rb','.php','.cs')) or Path(path).name.lower() in ('openapi.json','swagger.json') or ('openapi' in path.lower() and path.endswith('.json')):
            total+=int(size)
            if total>64_000_000: raise AnalysisLimitExceeded('Contract snapshot exceeds resource limit')
            result[path]=git(repo,'cat-file','blob',oid.decode()).decode('utf-8-sig','replace')
    return result


def analyze(repo, base, head, config, db):
    head = git(repo,'rev-parse','--verify','--end-of-options',head+'^{commit}').decode().strip()
    base = git(repo,'merge-base',base,head).decode().strip()
    old,previous,ow = snapshot(repo,base,config,db)
    new,current,nw = snapshot(repo,head,config,db)
    paths = [p.decode('utf-8','replace') for p in git(repo,'diff','--no-renames','--name-only','-z',base,head).split(b'\0') if p]
    changes = {}
    findings = []
    def flag(rule,path,line,message,revision=head):
        key = hashlib.sha256(json.dumps([rule,path,message]).encode()).hexdigest()[:20]
        findings.append(dict(id=key,rule=rule,path=path,line=line,message=message,revision=revision))
    old_text = _revision_text(repo, base, paths, changes=False)
    new_text = _revision_text(repo, head, paths, changes=False)
    contracts.analyze(old_text, new_text, set(paths), flag)
    for path in sorted(set(paths).intersection(old.keys() | new.keys())):
        patch = git(repo,'--literal-pathspecs','diff','--no-ext-diff','--no-textconv','--no-renames','-U0',base,head,'--',path)
        hunks = re.findall(rb'^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@',patch,re.M)
        ranges = [[int(n or b'1') for n in h] for h in hunks]
        changes[path] = dict(status='deleted' if path not in new else 'added' if path not in old else 'modified',ranges=ranges)
        before,after = old.get(path) or {},new.get(path) or {}
        for name,(sig,line,_) in before.get('definitions',{}).items():
            if name.startswith('_') or path in nw:
                continue
            entry = after.get('definitions',{}).get(name)
            if not entry or entry[0]!=sig:
                flag('Public interface',path,entry[1] if entry else line,f'Review callers of {name}: its declaration changed or was removed.',head if entry else base)
        if before.get('framework') and after.get('framework'):
            old_boundary=before['framework']['directives']
            new_boundary=after['framework']['directives']
            if old_boundary!=new_boundary:
                flag('Execution boundary',path,1,'The module directive changed from '+(', '.join(old_boundary) or 'unspecified')+' to '+(', '.join(new_boundary) or 'unspecified')+'. Review server and client consumers.')
        head_routes={(method,route) for method,route,_ in after.get('routes',[])}
        for method,route,line in before.get('routes',[]):
            if path not in nw and (method,route) not in head_routes:
                flag('Route contract',path,line,f'{method}({route}) disappeared from this module. Check existing clients.',base)
        base_routes={(method,route) for method,route,_ in before.get('routes',[])}
        for method,route,line in after.get('routes',[]):
            if (method,route) not in base_routes:
                flag('Route contract',path,line,f'{method}({route}) was added to this module. Review authentication, request validation and client contracts.')
        for caller,line,relationship in current[path]:
            if not relationship.startswith(('references ','likely reference to ')):
                continue
            symbol=relationship.removeprefix('references ').removeprefix('likely reference to ')
            required=after.get('required',{}).get(symbol,0)
            previous_required=before.get('required',{}).get(symbol)
            if previous_required is None or required<=previous_required:
                continue
            calls=(new.get(caller) or {}).get('call_arguments',{}).get(str(line),[])
            if len(calls)==1 and calls[0][1]<required:
                flag('Call compatibility',caller,line,f'{calls[0][0]} supplies {calls[0][1]} positional arguments. The changed declaration in {path} requires at least {required}.')
        for name,line in after.get('calls',[]):
            if name in ('eval','exec') and any(start <= line < start+length for _,_,start,length in ranges):
                flag('Dynamic execution',path,line,'Review the input passed to '+name+' before merging.')
        if 'migration' in path.lower() and path in new and after and not {'downgrade','backwards','reverse_code'}.intersection(after.get('definitions',{})):
            flag('Migration review',path,1,'No recognized rollback function was found. How would this change be reversed?')
    current=filter_graph(changes,new,current)
    previous=filter_graph(changes,old,previous)
    downstream = walk(changes,current)
    historical = {p:c for p,c in walk(changes,previous).items() if p not in downstream}
    from reference_selection import is_test, select
    for path in changes:
        if len({e[0] for e in current[path]})>=3:
            flag('Shared module',path,1,'Review this module with its direct consumers.')
    affected = set(changes)|set(downstream)
    services = {name:sorted(p for p in affected if fnmatchcase(p,pattern)) for name,pattern in config['services'].items()}
    refs = [[p,kind,*item] for p in sorted(affected) for kind in ('routes','http') for item in (new.get(p) or {}).get(kind,[])]
    commits = git(repo,'log','--format=%H',base+'..'+head).decode().splitlines()
    symbols = {}
    for path,change in changes.items():
        touched = set()
        for facts,offset in ((old.get(path),0),(new.get(path),2)):
            for name,(_,first,last) in (facts or {}).get('definitions',{}).items():
                if any(h[offset+1] and h[offset]<=last and h[offset]+h[offset+1]-1>=first for h in change['ranges']):
                    touched.add(name)
        if touched:
            symbols[path]=sorted(touched)
    test_coverage=select(symbols,new,current,set(changes))
    tests=sorted({t['path'] for row in test_coverage for t in row['tests']},key=lambda p:(p not in changes,p))
    for row in test_coverage:
        if row['status']=='no_reference':
            path,name=row['path'],row['symbol']
            entry=(new.get(path) or {}).get('definitions',{}).get(name)
            old_entry=(old.get(path) or {}).get('definitions',{}).get(name)
            flag('Test coverage review',path,(entry or old_entry)[1],f'No test references {name} in indexed static calls.',head if entry else base)
    impact_edges = sorted({(caller,line,kind,target) for target in affected for caller,line,kind in current[target]})
    old_targets=set(changes) | set(walk(changes,previous))
    base_tests=sorted(p for p in old_targets if p in old and is_test(p))
    base_services={name:sorted(p for p in old_targets if fnmatchcase(p,pattern)) for name,pattern in config['services'].items()}
    base_edges=sorted({(caller,line,kind,target) for target in old_targets for caller,line,kind in previous[target]})
    unresolved=[[p,line,reason] for p in sorted(affected) for line,reason in (new.get(p) or {}).get('unresolved',[])]
    analyzed_paths=sorted(p for p in changes if (new.get(p) or old.get(p)))
    report = dict(test_coverage=test_coverage,analyzed_paths=analyzed_paths,unresolved=unresolved,base_tests=base_tests,base_services=base_services,base_edges=base_edges,impact_edges=impact_edges,symbols=symbols,base=base,head=head,changes=changes,downstream=downstream,historical=historical,tests=tests,findings=findings,services=services,references=refs,skipped=sorted(set(ow+nw)),commits=commits,summary=f'{len(changes)} files changed across {len(commits)} commits. Static references connect them to {len(downstream)} downstream files and {len(tests)} candidate tests.')

    from guidance import enrich
    report['changed_paths']=paths
    report=enrich(report)
    from risk_gate import evaluate
    if any(path.endswith(('.ts', '.tsx', '.mts', '.cts')) or
           Path(path).name == 'tsconfig.json' or Path(path).match('tsconfig.*.json')
           for path in paths):
        try:
            report['caller_review'] = analyze_core(repo, base, head)
        except (OSError, subprocess.SubprocessError, ValueError, AnalysisLimitExceeded):
            report['caller_review'] = dict(findings=[], incomplete=True, decision='incomplete',
                                           analysis_gaps=['TypeScript analysis did not complete.'])
    report['risk_gate'] = evaluate(report, config)
    return report
