"""Dependency-free static facts for Go source. Conservative lexical analysis; never executes reviewed code."""
import re
from pathlib import PurePosixPath as Path

SUFFIXES = ('.go',)

def parse(source):
    text=source.decode('utf-8-sig','replace') if isinstance(source,bytes) else source
    facts=dict(imports=[],calls=[],definitions={},routes=[],http=[],unresolved=[],required={},call_arguments={},config=[])
    clean=re.sub(r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|`[^`]*`',lambda m:re.sub(r'[^\n]',' ',m.group()),text)
    facts['package']=next(iter(re.findall(r'(?m)^\s*package\s+(\w+)',clean)), '')
    facts['calls']=[[m.group(1),clean.count('\n',0,m.start())+1] for m in re.finditer(r'\b([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)?)\s*\(',clean)]
    # Strip comments and strings only for structural matching while preserving line positions.
    for match in re.finditer(r'(?m)^\s*import\s+(?:\((.*?)\)|"([^"]+)")',text,re.S):
        block=match.group(1) or ('"'+match.group(2)+'"')
        for line in block.splitlines():
            item=re.search(r'^\s*(?:(\w+)\s+)?"([^"]+)"',line)
            if item: facts['imports'].append([None,0,item.group(2),item.group(1),text.count('\n',0,match.start())+1,True])
    for m in re.finditer(r'(?m)^\s*func\s+(?:\([^)]*\)\s*)?([A-Z]\w*)\s*\(([^)]*)\)\s*(?:\([^\n{]*\)|[^{\n]*)',text):
        name,args=m.group(1),m.group(2)
        line=text.count('\n',0,m.start())+1
        sig=re.sub(r'\s+',' ',m.group(0).strip())
        end=line
        opening=clean.find('{',m.end())
        if opening>=0:
            depth=0
            for pos in range(opening,len(clean)):
                if clean[pos]=='{':depth+=1
                elif clean[pos]=='}':
                    depth-=1
                    if depth==0:
                        end=clean.count('\n',0,pos)+1;break
        facts['definitions'][name]=[sig,line,end]
        params=[p.strip() for p in args.split(',') if p.strip()]
        facts['required'][name]=sum(1 for p in params if '=' not in p)
    for m in re.finditer(r'(?m)^\s*type\s+([A-Z]\w*)\s+(struct|interface)\b',text):
        line=text.count('\n',0,m.start())+1
        facts['definitions'][m.group(1)]=[m.group(0).strip(),line,line]
    # Common Go HTTP route registrations and literal client requests.
    for m in re.finditer(r'(?i)(?:HandleFunc|Handle|Get|Post|Put|Patch|Delete|GET|POST|PUT|PATCH|DELETE)\s*\(\s*"([^"]+)"',text):
        route=m.group(1); line=text.count('\n',0,m.start())+1
        verb='ANY'
        prefix=text[max(0,m.start()-40):m.start()].lower()
        for v in ('get','post','put','patch','delete'):
            if re.search(r'\b'+v+r'\s*$',prefix): verb=v.upper(); break
        facts['routes'].append([verb,route,line])
    for m in re.finditer(r'http\.(?:Get|Post|Put|Patch|Delete)\s*\(\s*"(https?://[^\"]+)"',text):
        line=text.count('\n',0,m.start())+1
        facts['http'].append([m.group(0).split('(')[0],m.group(1),line])
    return facts

def module_path(configs):
    for path,raw in configs.items():
        if Path(path).name=='go.mod':
            m=re.search(r'(?m)^\s*module\s+(\S+)',raw)
            if m: return str(Path(path).parent).strip('.') , m.group(1).rstrip('/')
    return '', ''
