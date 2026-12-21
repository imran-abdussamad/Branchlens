// Trusted compiler only; project files are virtual, never executed.
const fs=require('fs'), p=require('path').posix;
// Only load from the trusted tool installation, never the scanned project.
const ts=require('./vendor/compiler.cjs');
const input=JSON.parse(fs.readFileSync(0,'utf8'));
const CALL_ERRORS=new Set([2322,2345,2353,2554,2555,2559,2739,2740,2741,2769,2575]);
function enclosingCall(file,position){
 let found;const down=n=>{if(position>=n.getStart(file)&&position<n.end){found=n;ts.forEachChild(n,down);}};ts.forEachChild(file,down);
 // An error inside a statement block belongs to that statement, not to an outer call.
 for(let n=found;n;n=n.parent){if(ts.isCallExpression(n)||ts.isNewExpression(n))return n;if(ts.isBlock(n))return;}
}
// Only a diagnostic on the explicit type argument of this call is attributable.
// A constraint failure inside a nested type annotation remains unexplained.
function diagnosticCall(file,d){
 if(CALL_ERRORS.has(d.code))return enclosingCall(file,d.start);
 if(d.code!==2344)return;
 const call=enclosingCall(file,d.start);
 if(call?.typeArguments?.some(t=>t.getStart(file)===d.start && t.end===d.start+d.length))return call;
}

// Only classify an inserted test argument when deleting one contiguous insertion
// restores the entire original file. Rewrites and ambiguous matches stay gaps.
function insertedRange(before,after){
 if(before===undefined)return [0,after.length];
 if(after.length<=before.length)return;
 let left=0,right=0;
 while(left<before.length && before[left]===after[left])left++;
 while(right<before.length && before[before.length-1-right]===after[after.length-1-right])right++;
 // Compare complete lines so common punctuation at the ends of unrelated
 // calls cannot make a new statement look like a partial edit.
 if(left>0)left=before.lastIndexOf('\n',left-1)+1;
 const suffixStart=before.length-right;
 if(suffixStart>0 && before[suffixStart-1]!=='\n'){
  const newline=before.indexOf('\n',suffixStart);
  right=newline===-1?0:before.length-newline-1;
 }
 if(left+right>=before.length)return [left,after.length-right];
}

function diagnosticKind(file,d,owner,range){
 if(d.code===2578 && isTest(file.fileName))return 'unused_test_expectation';
 if(d.code!==2322)return;
 const token=ts.getTokenAtPosition(file,d.start);
 if(token.kind===ts.SyntaxKind.ReturnKeyword && ts.isReturnStatement(token.parent))return 'return_type';
 if(!owner || !range || !isTest(file.fileName))return;
 if(owner.getStart(file)<range[0] || owner.end>range[1])return;
 if(owner.arguments?.some(arg=>arg.getStart(file)<=d.start && d.start+d.length<=arg.end)){
  return 'added_test_argument';
 }
}

// Match a property access only in the same lexical context. A different receiver
// or an ambiguous repeated call cannot establish that a member disappeared.
function memberIdentity(n, file) {
 const scope = [];
 for (let parent = n.parent; parent; parent = parent.parent) {
  if (ts.isClassLike(parent) || ts.isFunctionLike(parent)) {
   const outer=parent.parent;
   const first=outer && ts.isCallExpression(outer) && outer.arguments[0];
   // A literal registration name distinguishes otherwise identical callbacks.
   const label=first && ts.isStringLiteralLike(first) ? [outer.expression.getText(file), first.text] : null;
   scope.push([parent.kind, parent.name?.getText(file), label]);
  }
 }
 return JSON.stringify([file.fileName, scope, n.getText(file)]);
}

const isTest=f=>!/(^|\/)(fixtures?|__fixtures__|mocks?|__mocks__|snapshots?|__snapshots__)(\/|$)/i.test(f)&&/(\.(test|spec)\.[cm]?[jt]sx?$|(^|\/)(__tests__|tests?)\/)/i.test(f);
function explicitlyTypecheckedTest(file,map,root){
 const raw=map.get(root+'/package.json');
 if(!raw)return false;
 let scripts;
 try{scripts=Object.values(JSON.parse(raw).scripts||{});}catch{return false;}
 const typescript=/\.[cm]?tsx?$/.test(file), javascript=/\.[cm]?jsx?$/.test(file);
 return scripts.some(command=>{
  if(typeof command!=='string'||!/\btsc\b/.test(command))return false;
  if(typescript&&/(?:\*\*\/[^\s]*\.[cm]?tsx?|\b(?:test|tests|__tests__)[/\\][^\s]*\.[cm]?tsx?)/i.test(command))return true;
  if(javascript&&/(?:\*\*\/[^\s]*\.[cm]?jsx?|\b(?:test|tests|__tests__)[/\\][^\s]*\.[cm]?jsx?)/i.test(command))return true;
  return /(?:-p|--project)(?:\s+|=)(?:[^\s/]+\/)*(?:tsconfig[^/\s]*test|test\/tsconfig)\.json/i.test(command);
 });
}

// Keep normal TypeScript resolution first. Only the virtual snapshot can supply
// a fallback. Never read a package's executable entry point or run a build.
function addResolutionFallbacks(host,options,map,root,revision,trace,outputs){
 const kind=ts.getEmitModuleResolutionKind(options);
 const implicit=options.moduleResolution===undefined && kind===ts.ModuleResolutionKind.Classic;
 const legacy=implicit || kind===ts.ModuleResolutionKind.Node10;
 if(!legacy && (!outputs.size || kind===ts.ModuleResolutionKind.Classic))return;
 const cache=ts.createModuleResolutionCache(root,x=>x,options);
 const nodeOptions={...options,moduleResolution:ts.ModuleResolutionKind.Node10};
 const nodeCache=ts.createModuleResolutionCache(root,x=>x,nodeOptions);
 const emitCache=ts.createModuleResolutionCache(root,x=>x,options);
 const emittedDirs=new Set();
 for(const file of outputs.keys()){
  for(let d=p.dirname(file);d.startsWith(root+'/');d=p.dirname(d))emittedDirs.add(d);
 }
 const emittedHost={...host,
  directoryExists:d=>emittedDirs.has(d.replace(/\/$/,'')) || host.directoryExists(d),
  fileExists:f=>Boolean(outputs.get(f)) || host.fileExists(f)
 };
 function localSource(name,file){
  if(!/^(?:\.{1,2}\/)*\.{1,2}\/?$/.test(name))return;
  const folder=p.resolve(p.dirname(file),name);
  if(folder!==root && !folder.startsWith(root+'/'))return;
  const manifest=map.get(folder+'/package.json');
  if(!manifest)return;
  let pkg;
  try{pkg=JSON.parse(manifest);}catch{return;}
  if(!pkg || 'object'!==typeof pkg || 'exports' in pkg || 'typesVersions' in pkg)return;
  const types=pkg.types??pkg.typings, source=pkg.source;
  if(typeof types!=='string'||!types||typeof source!=='string'||p.isAbsolute(source))return;
  const target=p.resolve(folder,source);
  if(!target.startsWith(folder+'/')||target.includes('/node_modules/')||
     !/\.[cm]?tsx?$/.test(target)||!map.has(target))return;
  return {resolvedFileName:target,extension:ts.extensionFromPath(target),isExternalLibraryImport:false};
 }
 host.resolveModuleNameLiterals=(literals,file,redirect,opts,sourceFile)=>literals.map(literal=>{
  const name=literal.text;
  const mode=sourceFile && ts.getModeForUsageLocation(sourceFile,literal,opts);
  const original=ts.resolveModuleName(name,file,opts,host,cache,redirect,mode);
  if(original.resolvedModule || file.includes('/node_modules/') || redirect)return original;
  let resolved,reason;
  if(implicit){
   const candidate=ts.resolveModuleName(name,file,nodeOptions,host,nodeCache,undefined,mode).resolvedModule;
   if(candidate && map.has(candidate.resolvedFileName)){
    resolved=candidate;
    reason='implicit-classic-to-node';
   }
  }
  if(!resolved && legacy){
   resolved=localSource(name,file);
   reason='package-source';
  }
  if(!resolved && outputs.size){
   // Ask the compiler again with the predicted outputs visible. Its own
   // package exports, module conditions and extension rules still apply.
   const retry=ts.resolveModuleName(name,file,opts,emittedHost,emitCache,redirect,mode);
   const output=retry.resolvedModule?.resolvedFileName;
   const target=outputs.get(output);
   if(target && !map.has(output)){
    resolved={resolvedFileName:target,extension:ts.extensionFromPath(target),isExternalLibraryImport:false};
    reason='declaration-source';
   }
  }
  if(!resolved)return original;
  if(trace.length<100)trace.push({revision,from:file.slice(root.length+1),specifier:name,
    target:resolved.resolvedFileName.slice(root.length+1),reason});
  return {...original,resolvedModule:resolved};
 });
}
// Index only explicit compiler outputs from included project sources. Never
// infer an npm package entry, run a build or override an existing resolution.
function declarationOutputs(projects,root){
 const targets=new Map();
 for(const {config,options,roots} of projects){
  if(!config || !(options.declaration || options.composite) ||
     !(options.outDir || options.declarationDir) || options.outFile || options.noEmit)continue;
  for(const file of roots){
   if(file.includes('/node_modules/') || !/\.[cm]?tsx?$/.test(file) ||
      /\.d\.[cm]?ts$/.test(file) || options.rootDir && !file.startsWith(options.rootDir+'/'))continue;
   const parsed={options:{...options,configFilePath:config},fileNames:roots,errors:[]};
   const names=ts.getOutputFileNames(parsed,file,false);
   for(const output of names){
    if(!output.startsWith(root+'/') || output.includes('/node_modules/') ||
       !/\.(?:[cm]?js|d\.[cm]?ts)$/.test(output))continue;
    targets.set(output,targets.has(output)&&targets.get(output)!==file?null:file);
   }
  }
 }
 return targets;
}
// A missing bare import may be a path alias. Record only what the nearest
// manifest proves. Never infer a version or fetch a package from source text.
function inspectImport(file, diagnostic, map, manifests) {
 const token=ts.getTokenAtPosition(file,diagnostic.start);
 if(!ts.isStringLiteralLike(token))return;
 const specifier=token.text;
 if(!/^(?:@[a-z0-9_.-]+\/)?[a-z0-9_-][a-z0-9_.-]*(?:\/.*)?$/i.test(specifier))return;
 const name=specifier.split('/').slice(0,specifier.startsWith('@')?2:1).join('/');
 for(let dir=p.dirname(file.fileName);dir!=='/';dir=p.dirname(dir)){
  const path=dir+'/package.json';
  if(!map.has(path))continue;
  if(!manifests.has(path)){
   try{manifests.set(path,JSON.parse(map.get(path)));}catch{manifests.set(path,null);}
  }
  const pkg=manifests.get(path);
  const manifest=path.slice('/repo/'.length);
  if(!pkg||typeof pkg!=='object'||Array.isArray(pkg))return {specifier,manifest,state:'invalid'};
  if(pkg.name===name)return {specifier,manifest,state:'self'};
  const declared=['dependencies','devDependencies','peerDependencies','optionalDependencies']
   .some(field=>pkg[field] && typeof pkg[field]==='object' && Object.hasOwn(pkg[field],name));
  return {specifier,manifest,state:declared?'declared':'unlisted'};
 }
 return {specifier,manifest:null,state:'missing'};
}

const importGaps=new Map();
const resolutionFallbacks=[];
function index(files,revision){
 files={...(input.dependencies||{}),...files};
 const root='/repo', map=new Map(Object.entries(files).map(([k,v])=>[root+'/'+k,v]));
 const dirs=new Set(['/repo']); for(const f of map.keys()) for(let d=p.dirname(f);d!=='/';d=p.dirname(d)) dirs.add(d);
 // TypeScript probes directory imports both with and without a trailing slash.
 const hasDirectory=d=>dirs.has(d.replace(/\/$/,''));
 const sys={...ts.sys,fileExists:f=>map.has(f),readFile:f=>map.get(f),directoryExists:hasDirectory,getCurrentDirectory:()=>root,readDirectory:(d,ext,exclude,include,depth)=>ts.matchFiles(d,ext,exclude,include,true,root,depth,x=>({files:[...map.keys()].filter(f=>p.dirname(f)===x).map(f=>p.basename(f)),directories:[...dirs].filter(f=>p.dirname(f)===x).map(f=>p.basename(f))}),x=>x),getDirectories:d=>[...dirs].filter(x=>p.dirname(x)===d),realpath:f=>f};
 const defaults={noEmit:true,strict:true,target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.NodeNext,moduleResolution:ts.ModuleResolutionKind.NodeNext};
 const configs=[...map.keys()].filter(f=>!f.includes("/node_modules/")&&/\/tsconfig(?:\.[^/]+)?\.json$/.test(f));
 const manifests=new Map();
 const members=new Map(), projects=[], gaps=[], supplementalGaps=[], symbols=new Map(), calls=[], broken=[], references=[], errors=new Map();
 for(const config of configs){const c=ts.readConfigFile(config,sys.readFile); const parsed=ts.parseJsonConfigFileContent(c.config||{},sys,p.dirname(config),{},config); gaps.push(...[c.error,...parsed.errors].filter(Boolean).map(d=>config+': '+ts.flattenDiagnosticMessageText(d.messageText,' '))); projects.push({config,options:parsed.options,roots:parsed.fileNames,references:parsed.projectReferences});}
 const sources=[...map.keys()].filter(f=>!f.includes('/node_modules/') && /\.[cm]?tsx?$/.test(f));
 const javascriptTests=[...map.keys()].filter(f=>!f.includes('/node_modules/')&&isTest(f)&&/\.[cm]?jsx?$/.test(f));
 if(!configs.length)projects.push({options:defaults,roots:sources});
 // Check consumers excluded by build-only configs with their nearest project's
 // resolution settings. Never introduce test globals into the production program.
 const outputs=declarationOutputs(projects,root);
 for(const project of projects)project.options={...project.options,noEmit:true};
 const covered=new Set(projects.flatMap(project=>project.roots));
 const supplemental=new Map();
 for(const path of [...sources,...javascriptTests]){
  if(covered.has(path)||!isTest(path))continue;
  const owners=projects.filter(project=>project.config&&path.startsWith(p.dirname(project.config)+'/'));
  owners.sort((a,b)=>p.dirname(b.config).length-p.dirname(a.config).length ||
    Number(p.basename(b.config)==='tsconfig.json')-Number(p.basename(a.config)==='tsconfig.json'));
  const owner=owners[0];
  if(!supplemental.has(owner))supplemental.set(owner,[]);
  supplemental.get(owner).push(path);
 }
 for(const [owner,roots] of supplemental){
  const options={...(owner?.options||defaults),noEmit:true,allowJs:true,checkJs:false};
  for(const flag of ['rootDir','outDir','outFile','composite','tsBuildInfoFile','declarationDir'])delete options[flag];
  projects.push({options,roots,extra:new Set(roots),advisoryExtra:new Set(roots.filter(path=>!explicitlyTypecheckedTest(path,map,root)))});
 }
 for(const {options,roots,references:projectReferences,extra,advisoryExtra} of projects){
 const host=ts.createCompilerHost(options); const lib=host.getDefaultLibLocation(); const read=host.readFile, exists=host.fileExists;
 Object.assign(host,sys,{useSourceOfProjectReferenceRedirect:()=>true,useCaseSensitiveFileNames:()=>true,readFile:f=>map.get(f)??(f.startsWith(lib+'/lib.')?read(f):undefined),fileExists:f=>map.has(f)||(f.startsWith(lib+'/lib.')&&exists(f)),directoryExists:d=>hasDirectory(d)||d===lib,getSourceFile(f,l){const s=this.readFile(f);return s===undefined?undefined:ts.createSourceFile(f,s,l,true);}});
 addResolutionFallbacks(host,options,map,root,revision,resolutionFallbacks,outputs);
 const program=ts.createProgram({rootNames:roots,options,host,projectReferences}), checker=program.getTypeChecker();
 (extra&&advisoryExtra?.size===extra.size?supplementalGaps:gaps).push(...[...program.getOptionsDiagnostics(),...program.getGlobalDiagnostics()].map(d=>ts.flattenDiagnosticMessageText(d.messageText," ")));
 const loc=n=>({path:n.getSourceFile().fileName.slice(root.length+1),line:n.getSourceFile().getLineAndCharacterOfPosition(n.getStart()).line+1});
 function key(s){if(!s)return null;if(s.flags&ts.SymbolFlags.Alias){try{s=checker.getAliasedSymbol(s)}catch{return null}} const d=s.valueDeclaration||s.declarations?.[0]; if(!d||!d.getSourceFile().fileName.startsWith(root+'/'))return null; return d.getSourceFile().fileName.slice(root.length+1)+'::'+checker.getFullyQualifiedName(s).replace(/^"[^"]+"\./,'');}
 for(const f of program.getSourceFiles().filter(f=>f.fileName.startsWith(root+'/')&&!f.fileName.includes('/node_modules/')&&(!extra||extra.has(f.fileName)))){
 const diagnostics=program.getSemanticDiagnostics(f);
 const missingMembers = new Map(diagnostics.filter(d => d.code===2339 || d.code===2551)
   .map(d => [d.start, d]));
 const lines = f.text.split(/\r?\n/); const attributed=new Map();
 const path=f.fileName.slice(root.length+1);
 const range=revision==='head' && isTest(path) ? insertedRange(input.base[path],f.text) : undefined;
 for(const d of [...program.getSyntacticDiagnostics(f),...diagnostics]){
  if(d.start===undefined)continue;
  const line=f.getLineAndCharacterOfPosition(d.start).line+1;
  const owner=diagnosticCall(f,d);
  const e={path,line,code:d.code,message:ts.flattenDiagnosticMessageText(d.messageText,' '),
   source:lines[line-1]?.trim(),supplemental:Boolean(advisoryExtra?.has(f.fileName)),
   kind:diagnosticKind(f,d,owner,range),offset:d.start};
  errors.set([path,d.start,e.code].join(':'),e);
  if(owner){
   if(!attributed.has(owner))attributed.set(owner,[]);
   attributed.get(owner).push({code:d.code,line,message:e.message,offset:d.start,kind:e.kind});
  }
 }
 for(const d of diagnostics.filter(d=>[2304,2305,2306,2339,2459,2614,2724,2551,2307].includes(d.code))){if(d.start===undefined)continue; const line=f.getLineAndCharacterOfPosition(d.start).line+1; broken.push({path:f.fileName.slice(6),line,code:d.code,message:ts.flattenDiagnosticMessageText(d.messageText," "),token:f.text.slice(d.start,d.start+d.length),source:lines[line-1]?.trim()});}
 for(const d of diagnostics.filter(d=>[2307,2792,7016,2304,6305].includes(d.code))){
  const message=ts.flattenDiagnosticMessageText(d.messageText,' ');
  const path=f.fileName.slice(root.length+1);
  const info=d.start!==undefined && [2307,2792,7016].includes(d.code) && inspectImport(f,d,map,manifests);
  if(!info){gaps.push(path+': '+message);continue;}
  const line=f.getLineAndCharacterOfPosition(d.start).line+1;
  const id=JSON.stringify([path,line,d.code,message,info]);
  if(!importGaps.has(id))importGaps.set(id,{path,line,code:d.code,message,...info,revisions:[]});
  const revisions=importGaps.get(id).revisions;
  if(!revisions.includes(revision))revisions.push(revision);
 }
 function visit(n){if(ts.isIdentifier(n)){const k=key(checker.getSymbolAtLocation(n));if(k)references.push({...loc(n),key:k,text:n.text});}if((ts.isFunctionDeclaration(n)||ts.isMethodDeclaration(n)||ts.isVariableDeclaration(n))&&n.name&&ts.isIdentifier(n.name)){const s=checker.getSymbolAtLocation(n.name), k=key(s); if(k)symbols.set(k,{...loc(n),symbol:n.name.text,text:n.getText(),type:checker.typeToString(checker.getTypeAtLocation(n.name),n,ts.TypeFormatFlags.NoTruncation)});}
 if(ts.isPropertyAccessExpression(n)){
  const member=n.name;
  const expression=ts.isCallExpression(n.parent) && n.parent.expression===n ? n.parent : n;
  const id=memberIdentity(expression,f);
  const sym=checker.getSymbolAtLocation(member);
  const declaration=sym?.valueDeclaration || sym?.declarations?.[0];
  const diagnostic=missingMembers.get(member.getStart(f));
  const entry={...loc(member), symbol:member.text, offset:member.getStart(f)};
  if (diagnostic) {
   entry.error={code:diagnostic.code,message:ts.flattenDiagnosticMessageText(diagnostic.messageText,' ')};
  } else if (declaration && declaration.getSourceFile().fileName.startsWith(root+'/')) {
   entry.declaration=loc(declaration);
  }
  const prior=members.get(id);
  if(!members.has(id))members.set(id,entry);
  else if(JSON.stringify(prior)!==JSON.stringify(entry))members.set(id,null);
 }
 if(ts.isCallExpression(n)||ts.isNewExpression(n)){const target=ts.isPropertyAccessExpression(n.expression)?n.expression.name:n.expression;const s=checker.getSymbolAtLocation(target), k=key(s);if(k){const resolved=s.flags&ts.SymbolFlags.Alias?checker.getAliasedSymbol(s):s;const d=resolved.valueDeclaration||resolved.declarations[0];const signature=checker.getResolvedSignature(n);calls.push({...loc(n),offset:n.getStart(),key:k,text:n.getText(),symbol:resolved.getName(),declaration:loc(d),signature:signature?checker.signatureToString(signature):'',errors:attributed.get(n)||[]});}}
 ts.forEachChild(n,visit); } visit(f);
 } } return {members,symbols,references,errors:[...errors.values()],calls:[...new Map(calls.map(c=>[JSON.stringify(c),c])).values()],broken:[...new Map(broken.map(c=>[JSON.stringify(c),c])).values()],gaps,supplementalGaps,outputs};
}
function groupByKey(calls){const groups=new Map();for(const c of calls){if(!groups.has(c.key))groups.set(c.key,[]);groups.get(c.key).push(c);}return groups;}
const a=index(input.base,'base'),b=index(input.head,'head'),changed=new Set(input.changed), findings=[],test_coverage=[],tests=new Set(),explained=new Set();
for(const [id, member] of b.members){
 const prior=a.members.get(id);
 if (!member?.error || !prior?.declaration) continue;
 const {error,offset,...site}=member;
 findings.push({rule:'Removed symbol reference',confidence:'Evidence',...site,...error,
  declaration:{...prior.declaration,revision:input.base_sha}});
}
const oldCalls=groupByKey(a.calls), newCalls=groupByKey(b.calls);
for(const [key,current] of newCalls){
 const old=oldCalls.get(key)||[];
 for(const c of current){
 if(!c.errors.length || c.errors.some(e=>e.kind==='added_test_argument'))continue;
 const previous=old.filter(o=>o.path===c.path);
 const following=current.filter(o=>o.path===c.path);
 const same=previous.filter(o=>o.text===c.text);
 const exact=same.length===1 && following.filter(o=>o.text===c.text).length===1;
 const single=previous.length===1 && following.length===1;
 let match=exact?same[0]:single?previous[0]:undefined;
 // In unchanged files the line is stable, even for repeated identical calls.
 // A line with multiple identical calls cannot identify an individual site.
 if(!match && !changed.has(c.path) && Object.hasOwn(input.base,c.path)
    && input.base[c.path]===input.head[c.path]){
   const prior=same.filter(o=>o.line===c.line);
   if(prior.length===1 && following.filter(o=>o.text===c.text && o.line===c.line).length===1){
     match=prior[0];
   }
 }
 if(!match)continue;
 if(match.errors.length)continue;
 if(c.errors.some(e=>e.code===2344) && match.text!==c.text)continue;
 const before=a.symbols.get(key)?.type||match.signature, after=b.symbols.get(key)?.type||c.signature;
 c.errors.forEach(e=>explained.add([c.path,e.offset,e.code].join(':')));
 findings.push({rule:'Call compatibility',confidence:'Evidence',path:c.path,line:c.line,revision:input.head_sha,symbol:c.symbol,...(before!==after?{before}:{}),after,call:c.text,message:c.errors[0].message,code:c.errors[0].code,declaration:c.declaration});}
}
for(const [key,s] of b.symbols){if(a.symbols.get(key)?.text===s.text||isTest(s.path))continue;
 const current=newCalls.get(key)||[];
 const refs=[...new Map(current.filter(c=>isTest(c.path)).sort((x,y)=>Number(changed.has(y.path))-Number(changed.has(x.path))||x.path.localeCompare(y.path)||x.line-y.line).map(c=>[c.path,{path:c.path,line:c.line,changed:changed.has(c.path)}])).values()].slice(0,3);
 test_coverage.push({path:s.path,symbol:s.symbol,status:refs.length?'referenced':'no_reference',tests:refs});
 current.filter(c=>isTest(c.path)).forEach(c=>tests.add(c.path));
}
for(const [key,s] of a.symbols){if(b.symbols.has(key)||isTest(s.path))continue;
 const old=oldCalls.get(key)||[];
 const candidates=[...b.symbols.entries()].filter(([k,t])=>!a.symbols.has(k)&&t.text.replace(t.symbol,'$NAME')===s.text.replace(s.symbol,'$NAME'));
 const rename=candidates.length===1?candidates[0][1].symbol:null;
 for(const c of a.references.filter(r=>r.key===key)){const lines=(input.base[c.path]||'').split(/\r?\n/); const source=lines[c.line-1]?.trim();
 for(const d of b.broken.filter(d=>d.code!==2339&&d.code!==2551&&d.path===c.path&&c.text===d.token&& (d.source===source || a.references.filter(r=>r.path===c.path&&r.text===c.text).every(r=>r.key===key))&&d.token&& !a.broken.some(o=>o.path===d.path&&o.token===d.token&&o.code===d.code))){findings.push({rule:'Removed symbol reference',confidence:'Evidence',path:d.path,line:d.line,revision:input.head_sha,symbol:s.symbol,message:d.message,code:d.code,declaration:{path:s.path,line:s.line,revision:input.base_sha},...(rename?{possible_replacement:rename}:{})});}}
 const refs=[...new Map(old.filter(c=>isTest(c.path)).sort((x,y)=>Number(changed.has(y.path))-Number(changed.has(x.path))).map(c=>[c.path,{path:c.path,line:c.line,changed:changed.has(c.path)}])).values()].slice(0,3);
 test_coverage.push({path:s.path,symbol:s.symbol,status:refs.length?'referenced':'no_reference',tests:refs,revision:input.base_sha});
 old.filter(c=>isTest(c.path)).forEach(c=>tests.add(c.path));
}
const unique=[...new Map(findings.map(f=>[JSON.stringify(f),f])).values()]; findings.splice(0,findings.length,...unique);
const identity=e=>JSON.stringify([e.path,e.code,e.source,e.message,e.supplemental]), seen=new Map();
for(const e of a.errors)seen.set(identity(e),(seen.get(identity(e))||0)+1);
const removedSites=new Set();
for(const x of findings)if(x.rule==='Removed symbol reference')removedSites.add([x.path,x.line,x.code].join(':'));
const introduced=b.errors.filter(e=>{const k=identity(e),left=seen.get(k)||0;if(left){seen.set(k,left-1);return false;}return !explained.has([e.path,e.offset,e.code].join(':')) && !removedSites.has([e.path,e.line,e.code].join(':'));});
const supplementalDiagnostics=introduced.filter(e=>e.supplemental).map(({supplemental,kind,offset,...e})=>e);
const compilerDiagnostics=introduced.filter(e=>!e.supplemental && e.kind)
 .map(({path,line,code,message,kind})=>({path,line,code,message,kind,revision:input.head_sha}));
const unexplainedRows=introduced.filter(e=>!e.supplemental && !e.kind);
const unexplained=unexplainedRows.slice(0,20).map(e=>'New compiler error without a call finding: '+e.path+':'+e.line+' '+e.message);
if(unexplainedRows.length>20)unexplained.push((unexplainedRows.length-20)+' more new compiler errors');
for(const f of changed)if(isTest(f))tests.add(f);
const generatedOutput=path=>[a.outputs,b.outputs].some(outputs=>{const source=outputs.get('/repo/'+path);return typeof source==='string'&&source.startsWith('/repo/')&&!source.includes('/node_modules/');});
const unsupported=input.changed.filter(path=>/\.[cm]?jsx?$/.test(path)&&!isTest(path)&&!generatedOutput(path)).map(path=>'Unsupported changed source: '+path);
const importEvidence=[...importGaps.values()];
const importMessages=importEvidence.map(item=>{
 const context={
  unlisted:'Package name absent from '+item.manifest+'. Check aliases or supply verified dependency declarations.',
  declared:'Package listed in '+item.manifest+'. Check the installed types and package exports.',
  self:'Self-reference in '+item.manifest+'. Check the package exports.',
  invalid:'Check invalid '+item.manifest+'.',
  missing:'No enclosing package.json in the snapshot. Check aliases and dependency declarations.'
 };
 return item.path+':'+item.line+' ['+item.revisions.join(' + ')+'] '+item.message+' '+context[item.state];
});
const gaps=[...new Set([...importMessages,...a.gaps,...b.gaps,...input.gaps,...unsupported,...unexplained])];console.log(JSON.stringify({version:2,resolution_fallbacks:resolutionFallbacks,compiler:ts.version,engine:'typescript-checker',base:input.base_sha,head:input.head_sha,compiler_diagnostics:compilerDiagnostics,decision:findings.length||compilerDiagnostics.length?'review':gaps.length?'incomplete':'no_detected_breakage',incomplete:!!gaps.length,analysis_gaps:gaps,unresolved_imports:importEvidence,supplemental_diagnostics:supplementalDiagnostics,supplemental_gaps:[...new Set([...a.supplementalGaps,...b.supplementalGaps])],findings,test_coverage,tests:[...tests].filter(f=>Object.hasOwn(input.head,f)&&/\.[cm]?[jt]sx?$/.test(f)).sort(),next_actions:[...(compilerDiagnostics.length?['Review new compiler diagnostics']:[]),...(findings.length?['Fix flagged call sites']:[]),...(test_coverage.some(t=>t.status==='no_reference')?['Add or identify tests for unreferenced symbols']:[]),...(gaps.length?['Resolve analysis gaps']:[]),...(supplementalDiagnostics.length?['Review supplemental test diagnostics outside the configured project']:[])]}));
