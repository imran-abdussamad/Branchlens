"""Framework conventions inferred from committed filenames and syntax."""
from collections import defaultdict
import json
import posixpath
from pathlib import PurePosixPath as Path
import re
from urllib.parse import urlsplit

BOUNDARIES={'layout','loading','error','template','not-found','global-error','default'}


def pattern(route):
    """Compile only supported segment tokens. Treat all other characters literally."""
    result=''
    rank=[]
    for piece in route.strip('/').split('/'):
        if piece.startswith('[[...') or (piece.startswith(':') and piece.endswith('*')):
            result+='(?:/.*)?'
            rank.append(0)
        elif piece.startswith('[...') or (piece.startswith(':') and piece.endswith('+')):
            result+='/.*' if piece.startswith(':') else '/.+'
            rank.append(1)
        elif piece.startswith(('[',':')):
            result+='/[^/]+'
            rank.append(2)
        else:
            result+='/'+re.escape(piece)
            rank.append(3)
    return re.compile('^'+result+'/?$'),tuple(rank+[4])


def inside(path,root):
    return root=='.' or path==root or path.startswith(root+'/')


def joined(root,part):
    return str(Path(root)/part)


def apply(files,configs,edges,bindings):
    pkgs={}
    for path,raw in configs.items():
        if Path(path).name=='package.json':
            try:
                pkg=json.loads(raw)
                if isinstance(pkg,dict):
                    pkgs[str(Path(path).parent)]=pkg
            except ValueError:
                pass
    ordered=sorted(pkgs,key=len,reverse=True)
    groups=defaultdict(dict)
    for path,facts in files.items():
        if facts and 'framework' in facts:
            root=next((p for p in ordered if inside(path,p)),'.')
            groups[root][path]=facts
    for root,group in groups.items():
        pkg=pkgs.get(root,{})
        is_next=any(isinstance(pkg.get(k),dict) and 'next' in pkg[k] for k in ('dependencies','devDependencies','peerDependencies'))
        is_next|=any(joined(root,'next.config.'+ext) in files for ext in ('js','ts','mjs','cjs','mts'))
        analyze_group(root,group,files,is_next,edges,bindings)


def analyze_group(root,group,files,is_next,edges,bindings):
    endpoints=[]
    pages=[]
    boundaries=[]
    proxies=[]
    mounts=defaultdict(set)
    def add(source,consumer,line,reason):
        if source!=consumer:
            edges[source].append((consumer,line,reason))

    def endpoint(path,url,verb,line):
        regex,rank=pattern(url)
        endpoints.append((regex,rank,verb,path))
        group[path]['routes'].append([verb,url,line])

    options={}
    for ext in ('js','ts','mjs','mts','cjs'):
        config=group.get(joined(root,'next.config.'+ext))
        if config:
            options.update(config['framework']['settings'])
    extensions=options.get('pageExtensions',['js','jsx','ts','tsx'])
    base_path=options.get('basePath','').rstrip('/')
    origins={}
    if is_next:
        for router in ('app','pages'):
            primary=joined(root,router)
            origins[router]=primary if any(p.startswith(primary+'/') for p in files) else joined(root,'src/'+router)

    for path,facts in group.items():
        info=facts['framework']
        for prefix,alias,_ in info['mounts']:
            target=bindings.get((path,alias))
            if target:
                mounts[target].add((path,prefix.rstrip('/')))
        if not is_next:
            continue
        original=Path(path)
        extension=next((e for e in sorted(extensions,key=len,reverse=True) if original.name.endswith('.'+e)),None)
        if not extension:
            continue
        p=original.with_name(original.name[:-(len(extension)+1)]+'.js')
        if p.stem in ('middleware','proxy') and str(p.parent) in (root,joined(root,'src')):
            proxies.append((path,info['matchers']))
        for router,base in origins.items():
            if not path.startswith(base+'/'):
                continue
            relative=p.relative_to(base)
            parts=list(relative.parent.parts)
            if router=='app' and any(seg.startswith('_') for seg in parts):
                continue
            if router=='app' and any(seg.startswith(('(.)','(..)','(...)')) for seg in parts):
                continue
            segments=[seg for seg in parts if not seg.startswith(('(','@'))] if router=='app' else parts
            if router=='app':
                if p.stem in BOUNDARIES:
                    boundaries.append((path,str(p.parent),'app',p.stem))
                    continue
                if p.stem not in ('page','route'):
                    continue
            else:
                if str(relative.with_suffix('')) in ('_app','_document','_error'):
                    boundaries.append((path,base,'pages',p.stem))
                    continue
                if p.stem!='index':
                    segments.append(p.stem)
            url='/'+ '/'.join(segments)
            api=p.stem=='route' if router=='app' else bool(segments and segments[0]=='api')
            pages.append((path,url,router,api))
            if api:
                for verb in info['verbs'] if router=='app' else ['ANY']:
                    endpoint(path,base_path+url,verb,1)
            else:
                facts['routes'].append(['PAGE',url,1])
    for path,url,router,api in pages:
        for ext in ('js','mjs','ts','mts','cjs'):
            config=joined(root,'next.config.'+ext)
            if config in files:
                add(config,path,1,'potential Next.js configuration impact')
        if not api:
            for boundary,folder,kind,label in boundaries:
                if kind==router and inside(path,folder):
                    add(boundary,path,1,'Next.js '+label+' boundary')
        for proxy,matchers in proxies:
            if matchers is None or any(pattern(m)[0].fullmatch(url) for m in matchers):
                add(proxy,path,1,'Next.js request interception')
            elif any(m=='<computed>' or '(' in m or '[' in url for m in matchers):
                add(proxy,path,1,'possible Next.js matcher overlap')
    def prefixes(module,trail):
        if module in trail:
            return set()
        if module not in mounts:
            return {''}
        return {base+prefix for parent,prefix in mounts[module] for base in prefixes(parent,trail|{module})}
    for path,facts in group.items():
        for verb,route,line in facts['framework']['serverRoutes']:
            endpoint(path,route,verb,line)
        for rel,line in facts['framework']['assets']:
            target=posixpath.normpath(posixpath.join(posixpath.dirname(path),rel))
            if target in files:
                add(target,path,line,'module-relative URL reference')
        for _,verb,route,line in facts['framework']['handlers']:
            for prefix in prefixes(path,set()):
                endpoint(path,prefix+route,verb,line)
    for path,facts in group.items():
        info=facts['framework']
        for raw,verb,line in info['requests']:
            if not raw.startswith('/') or raw.startswith('//'):
                continue
            url=raw.split('?',1)[0].split('#',1)[0]
            matches=[(rank,target) for regex,rank,method,target in endpoints if method in (verb,'ANY') and regex.fullmatch(url)]
            if matches:
                best=max(rank for rank,_ in matches)
                for rank,target in matches:
                    if rank==best:
                        add(target,path,line,'likely '+verb+' consumer of '+url)
        for raw,line in info['links']:
            if raw.startswith('/') and not raw.startswith('//'):
                url=urlsplit(raw).path
                for target,route,_,api in pages:
                    if not api and pattern(route)[0].fullmatch(url):
                        add(target,path,line,'Next.js Link to '+url)
