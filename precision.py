"""Propagate named exports through pure forwarding modules."""
from collections import defaultdict,deque
import ast


def shadowed_calls(tree):
    result=set()
    def visit(node,blocked):
        if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.Lambda)):
            args=node.args
            params=[*args.posonlyargs,*args.args,*args.kwonlyargs,args.vararg,args.kwarg]
            # Defaults and decorators are evaluated in the enclosing scope.
            for child in [*args.defaults,*args.kw_defaults,*getattr(node,'decorator_list',[])]:
                if child:visit(child,blocked)
            inner=blocked|{a.arg for a in params if a}
            for child in node.body if isinstance(node.body,list) else [node.body]:
                visit(child,inner)
            return
        if isinstance(node,ast.Call):
            root=node.func
            while isinstance(root,ast.Attribute):root=root.value
            if isinstance(root,ast.Name) and root.id in blocked:
                result.add(id(node))
        for child in ast.iter_child_nodes(node):visit(child,blocked)
    visit(tree,set())
    return result


def filter_graph(seeds,files,edges):
    # None means the entire module may be affected. A set contains exported names.
    states={p:None for p in seeds}
    queue=deque(states)
    allowed=defaultdict(set)
    lookup={}
    for path,facts in files.items():
        if facts and 'modules' in facts:
            lookup[path]={}
            for _,line,kind,aliases in facts['modules']:
                key=(line,kind)
                lookup[path][key]=None if key in lookup[path] else aliases
    while queue:
        target=queue.popleft()
        names=states[target]
        for caller,line,kind in edges.get(target,[]):
            aliases=lookup.get(caller,{}).get((line,kind))
            # A line may contain multiple declarations. Ambiguous evidence stays broad.
            if aliases and names is not None and not any(src=='*' or src in names for _,src in aliases):
                continue
            allowed[target].add((caller,line,kind))
            propagated=None
            if kind=='re-exports' and (files.get(caller) or {}).get('pure_barrel') and aliases:
                propagated={dest for dest,src in aliases if names is None or src in names}
                if not propagated:continue
            elif kind=='re-exports' and (files.get(caller) or {}).get('pure_barrel') and line in files[caller].get('star_lines',[]):
                if names is not None:
                    propagated=names-{'default'}
                elif (files.get(target) or {}).get('closed_exports'):
                    propagated=set(files[target]['definitions'])-{'default'}
                if propagated==set():continue
            if caller in states:
                previous=states[caller]
                if previous is None or propagated is not None and propagated<=previous:continue
                if propagated is not None:propagated=propagated|previous
            states[caller]=propagated
            queue.append(caller)
    return defaultdict(list,{p:sorted(es) for p,es in allowed.items()})
