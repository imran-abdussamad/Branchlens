"""Repository-scoped read-only agent queries."""
from contextlib import contextmanager
import json
from pathlib import Path
import subprocess
import tempfile

from engine import analyze,snapshot,walk,frontend
from precision import filter_graph
from review import git
from store import DEFAULT,connect,init
from summary import explain

TOOLS={
 'preflight':'Primary agent check before committing or opening a PR. Returns compact actionable findings and symbol test references.',
 'impact_of_diff':'Analyze a commit range, or a unified patch applied to base. Returns impact, findings, tests and evidence.',
 'callers_of':'List direct and transitive consumers of a repository-relative file at head, with source evidence.',
 'tests_for':'List statically related tests for a repository-relative file at head, with dependency chains.'}

def schema(tool):
    props={'head':{'type':'string','default':'HEAD'}}
    if tool in ('impact_of_diff','preflight'):
        props.update(base={'type':'string'},patch={'type':'string','description':'Git unified diff against base; omit head when supplied.'})
    else:props['path']={'type':'string'}
    return {'type':'object','properties':props,'required':['base' if tool in ('impact_of_diff','preflight') else 'path'],'additionalProperties':False}

def revision(repo,ref):
    if not ref or ref.startswith('-') or len(ref)>256:raise ValueError('Invalid Git revision')
    return git(repo,'rev-parse','--verify','--end-of-options',ref+'^{commit}').decode().strip()

@contextmanager
def revisions(repo,args):
    base=revision(repo,args['base'])
    if 'patch' not in args:
        yield repo,base,revision(repo,args.get('head','HEAD'))
        return
    if 'head' in args:raise ValueError('Use patch or head, not both')
    patch=args['patch'].encode()
    if len(patch)>4_000_000:raise ValueError('Patch exceeds 4 MB')
    if not patch:
        yield repo,base,base
        return
    with tempfile.TemporaryDirectory() as tmp:
        # Independent index and object store; no checkout, hooks or tracked files run.
        subprocess.run(['git','clone','--quiet','--shared','--no-checkout','--',str(repo),tmp],check=True)
        git(tmp,'read-tree',base)
        subprocess.run(['git','-C',tmp,'apply','--cached','--whitespace=nowarn','-'],input=patch,check=True)
        tree=git(tmp,'write-tree').decode().strip()
        head=git(tmp,'-c','user.name=BranchLens','-c','user.email=local@invalid','commit-tree',tree,'-p',base,'-m','Pre-PR diff').decode().strip()
        yield tmp,base,head

def query(repo,cache,tool,args,config=None):
    if tool not in TOOLS or not isinstance(args,dict):raise ValueError('Unknown tool or invalid arguments')
    spec=schema(tool)
    if set(args)-set(spec['properties']) or not set(spec['required'])<=set(args) or not all(isinstance(v,str) for v in args.values()):
        raise ValueError('Invalid tool arguments')
    if tool in ('preflight','impact_of_diff'):
        from symbol_core import analyze_core
        with revisions(repo,args) as (directory,base,head):
            # Review only what the branch introduced, not later work on the base branch.
            base=git(directory,'merge-base',base,head).decode().strip()
            return analyze_core(directory,base,head)
    cfg=DEFAULT if config is None else config
    init(cache)
    with connect(cache) as db:
        if tool in ('impact_of_diff','preflight'):
            with revisions(repo,args) as (directory,base,head):
                report=analyze(directory,base,head,cfg,db)
                if tool=='preflight':
                    from preflight import compact
                    return compact(report)
                report['summary']=explain(report)
                return report
        head=revision(repo,args.get('head','HEAD'))
        files,edges,skipped=snapshot(repo,head,cfg,db)
        path=args['path']
        if path not in files:raise ValueError('File is absent or ignored at this revision')
        chains=walk([path],filter_graph([path],files,edges))
        if tool=='tests_for':
            from reference_selection import is_test as test
            chains={p:c for p,c in chains.items() if test(p)}
            if test(path):chains[path]=[]
        return {'head':head,'path':path,'results':chains,'skipped':skipped}
