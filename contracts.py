"""Cross-revision API contract and database migration impact analysis."""
import json,re
from pathlib import PurePosixPath

HTTP={'get','put','post','delete','options','head','patch','trace'}

def _resolve(value, root, seen=(), depth=0):
    if depth>30:return value
    if isinstance(value,dict):
        ref=value.get('$ref','')
        if isinstance(ref,str) and ref.startswith('#/') and ref not in seen:
            target=root
            try:
                for part in ref[2:].split('/'):target=target[part.replace('~1','/').replace('~0','~')]
                return _resolve(target,root,seen+(ref,),depth+1)
            except (KeyError,TypeError):pass
        return {k:_resolve(v,root,seen,depth+1) for k,v in value.items()}
    if isinstance(value,list):return [_resolve(v,root,seen,depth+1) for v in value]
    return value

def schema_changes(old,new,location,request=True):
    if not isinstance(old,dict) or not isinstance(new,dict):return []
    result=[]
    if old.get('type')!=new.get('type') and 'type' in old and 'type' in new:result.append(location+' type changed')
    a,b=set(old.get('required',[])),set(new.get('required',[]))
    for k in sorted(b-a if request else a-b):result.append(location+' required property '+k+(' added' if request else ' no longer guaranteed'))
    a,b=old.get('properties',{}),new.get('properties',{})
    for k in sorted(set(a)-set(b)):result.append(location+' property '+k+' removed')
    for k in sorted(set(a)&set(b)):result.extend(schema_changes(a[k],b[k],location+'.'+k,request))
    if 'items' in old and 'items' in new:result.extend(schema_changes(old['items'],new['items'],location+'[]',request))
    if isinstance(old.get('enum'),list) and isinstance(new.get('enum'),list):
        x,y=old['enum'],new['enum']
        if any(v not in y for v in x) if request else any(v not in x for v in y):result.append(location+' enum compatibility changed')
    return result

def operation_changes(old,new):
    result=[]
    a={(p.get('in'),p.get('name')):p for p in old.get('parameters',[]) if isinstance(p,dict)}
    b={(p.get('in'),p.get('name')):p for p in new.get('parameters',[]) if isinstance(p,dict)}
    for k,p in b.items():
        if p.get('required') and not a.get(k,{}).get('required'):result.append('required parameter '+str(k[1])+' added')
        if k in a:result.extend(schema_changes(a[k].get('schema',a[k]),p.get('schema',p),str(k[1])))
    def content(a,b,label,request):
        for media,item in a.get('content',{}).items():
            if media not in b.get('content',{}):result.append(label+' media type '+media+' removed')
            else:result.extend(schema_changes(item.get('schema',{}),b['content'][media].get('schema',{}),label,request))
    a,b=old.get('requestBody',{}),new.get('requestBody',{})
    if b.get('required') and not a.get('required'):result.append('request body became required')
    content(a,b,'request',True)
    a,b=old.get('responses',{}),new.get('responses',{})
    for code in a:
        if code not in b:result.append('response '+str(code)+' removed')
        else:
            content(a[code],b[code],'response '+str(code),False)
            result.extend(schema_changes(a[code].get('schema',{}),b[code].get('schema',{}),'response '+str(code),False))
    return result

def _openapi(raw):
    try: data=json.loads(raw)
    except (ValueError,TypeError):
        try:
            import yaml
            data=yaml.safe_load(raw)
        except (ImportError, ValueError, yaml.YAMLError if "yaml" in locals() else ValueError): data=None
    routes={}
    if isinstance(data,dict):
        for path,item in (data.get('paths') or {}).items():
            if isinstance(item,dict):
                for method,op in item.items():
                    if method.lower() in HTTP:
                        routes[(method.upper(),path)]=_resolve(op,data) if isinstance(op,dict) else {}
        return routes
    # Conservative OpenAPI YAML path/method extraction; avoids an undeclared YAML dependency.
    current=None
    for line in raw.splitlines():
        p=re.match(r'^\s{2}(/[^:#]+):\s*(?:#.*)?$',line)
        if p: current=p.group(1).strip(); continue
        m=re.match(r'^\s{4}(get|put|post|delete|options|head|patch|trace):',line,re.I)
        if m and current: routes[(m.group(1).upper(),current)]={}
    return routes

def _migration(raw):
    tables=set(); operations=[]
    patterns=[(r'(?i)\b(?:create|alter|drop|truncate)\s+table\s+(?:if\s+(?:not\s+)?exists\s+)?["`]?([\w.]+)', 'table'),
              (r'(?i)\b(?:add|drop|alter|rename)\s+(?:column\s+)?["`]?([\w]+)', 'column')]
    for pat,kind in patterns:
        for m in re.finditer(pat,raw):
            value=m.group(1); tables.add(value if kind=='table' else value)
            operations.append((kind,value,m.start()))
    destructive=bool(re.search(r'(?i)\b(drop\s+table|drop\s+column|truncate\s+table|alter\s+column[^;]*\btype\b)',raw))
    return tables,operations,destructive

def analyze(old_files,new_files,changes,flag):
    old_specs={p:_openapi(raw) for p,raw in old_files.items() if PurePosixPath(p).name.lower() in ('openapi.json','openapi.yaml','openapi.yml','swagger.json','swagger.yaml','swagger.yml') or '/openapi/' in p.lower()}
    new_specs={p:_openapi(raw) for p,raw in new_files.items() if PurePosixPath(p).name.lower() in ('openapi.json','openapi.yaml','openapi.yml','swagger.json','swagger.yaml','swagger.yml') or '/openapi/' in p.lower()}
    for path in sorted(set(old_specs)|set(new_specs)):
        before,after=old_specs.get(path,{}),new_specs.get(path,{})
        for method,route in sorted(set(before)-set(after)):
            flag('API contract',path,1,f'OpenAPI operation {method} {route} was removed. Existing clients may break.')
        for method,route in sorted(set(after)-set(before)):
            flag('API contract',path,1,f'OpenAPI operation {method} {route} was added. Review authentication, schemas and client generation.')
        for key in sorted(set(before)&set(after)):
            if before[key]!=after[key]:
                old_op,new_op=before[key],after[key]
                for detail in operation_changes(old_op,new_op):
                    flag('API compatibility',path,1,f'{key[0]} {key[1]}: {detail}. Potential client incompatibility.')
                if old_op.get('operationId')!=new_op.get('operationId'):
                    detail='operationId changed'
                else:
                    changed_keys=sorted(k for k in set(old_op)|set(new_op) if old_op.get(k)!=new_op.get(k))
                    detail='contract fields changed: '+', '.join(changed_keys)
                flag('API contract',path,1,f'OpenAPI operation {key[0]} {key[1]} {detail}. Review parameters, request bodies, response schemas and generated clients.')
    old_migrations={p:_migration(raw) for p,raw in old_files.items() if re.search(r'(migrat|schema|\.sql$)',p,re.I)}
    new_migrations={p:_migration(raw) for p,raw in new_files.items() if re.search(r'(migrat|schema|\.sql$)',p,re.I)}
    changed_tables=set()
    for path in sorted(set(old_migrations)|set(new_migrations)):
        if path not in changes: continue
        before=old_migrations.get(path,(set(),[],False)); after=new_migrations.get(path,(set(),[],False))
        changed_tables.update(before[0] | after[0])
        if path not in new_migrations: flag('Migration impact',path,1,'Migration removed; verify migration history and deployed environments.')
        elif path in old_migrations and old_files[path]!=new_files[path]: flag('Migration impact',path,1,'Existing migration edited; verify checksums and already-deployed databases.')
        if after[2]: flag('Migration impact',path,1,'Destructive SQL detected. Identify dependent queries, data-loss risk and a tested rollback before merging.')
        if path in new_migrations and after[0] and not after[1]:
            flag('Migration impact',path,1,'Migration changes schema objects; verify the corresponding application rollout and rollback sequence.')
    if changed_tables:
        for path,raw in new_files.items():
            if path in new_migrations: continue
            for table in sorted(changed_tables):
                if re.search(r'(?i)(?<!\w)'+re.escape(table)+r'(?!\w)',raw):
                    flag('Migration impact',path,1,f'Application source references schema object {table}, which is changed by this PR. Verify query and deployment compatibility.')
