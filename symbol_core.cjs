// Trusted compiler only; project files are virtual, never executed.
const ts=require('./vendor/typescript.cjs'), fs=require('fs'), p=require('path').posix;
const input=JSON.parse(fs.readFileSync(0,'utf8'));
function index(files){
 files={...(input.dependencies||{}),...files};
 const root='/repo', map=new Map(Object.entries(files).map(([k,v])=>[root+'/'+k,v]));
 const dirs=new Set(['/repo']); for(const f of map.keys()) for(let d=p.dirname(f);d!=='/';d=p.dirname(d)) dirs.add(d);
 const sys={...ts.sys,fileExists:f=>map.has(f),readFile:f=>map.get(f),directoryExists:d=>dirs.has(d),getCurrentDirectory:()=>root,readDirectory:(d,ext,exclude,include,depth)=>ts.matchFiles(d,ext,exclude,include,true,root,depth,x=>({files:[...map.keys()].filter(f=>p.dirname(f)===x).map(f=>p.basename(f)),directories:[...dirs].filter(f=>p.dirname(f)===x).map(f=>p.basename(f))}),x=>x),getDirectories:d=>[...dirs].filter(x=>p.dirname(x)===d),realpath:f=>f};
 const defaults={noEmit:true,strict:true,target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.NodeNext,moduleResolution:ts.ModuleResolutionKind.NodeNext};
 const configs=[...map.keys()].filter(f=>/\/tsconfig(?:\.[^/]+)?\.json$/.test(f));
 const projects=[], gaps=[], symbols=new Map(), calls=[], broken=[], references=[];
 for(const config of configs){const c=ts.readConfigFile(config,sys.readFile); const parsed=ts.parseJsonConfigFileContent(c.config||{},sys,p.dirname(config),{},config); gaps.push(...[c.error,...parsed.errors].filter(Boolean).map(d=>config+': '+ts.flattenDiagnosticMessageText(d.messageText,' '))); projects.push({options:{...parsed.options,noEmit:true},roots:parsed.fileNames,references:parsed.projectReferences});}
 if(!configs.length)projects.push({options:defaults,roots:[...map.keys()].filter(f=>/\.(?:ts|tsx|mts|cts)$/.test(f))});
 for(const {options,roots,references:projectReferences} of projects){
 const host=ts.createCompilerHost(options); const lib=host.getDefaultLibLocation(); const read=host.readFile, exists=host.fileExists;
 Object.assign(host,sys,{useSourceOfProjectReferenceRedirect:()=>true,useCaseSensitiveFileNames:()=>true,readFile:f=>map.get(f)??(f.startsWith(lib+'/lib.')?read(f):undefined),fileExists:f=>map.has(f)||(f.startsWith(lib+'/lib.')&&exists(f)),directoryExists:d=>dirs.has(d)||d===lib,getSourceFile(f,l){const s=this.readFile(f);return s===undefined?undefined:ts.createSourceFile(f,s,l,true);}});
 const program=ts.createProgram({rootNames:roots,options,host,projectReferences}), checker=program.getTypeChecker();
 gaps.push(...[...program.getOptionsDiagnostics(),...program.getGlobalDiagnostics()].map(d=>ts.flattenDiagnosticMessageText(d.messageText," ")));
 const loc=n=>({path:n.getSourceFile().fileName.slice(root.length+1),line:n.getSourceFile().getLineAndCharacterOfPosition(n.getStart()).line+1});
 function key(s){if(!s)return null;if(s.flags&ts.SymbolFlags.Alias){try{s=checker.getAliasedSymbol(s)}catch{return null}} const d=s.valueDeclaration||s.declarations?.[0]; if(!d||!d.getSourceFile().fileName.startsWith(root+'/'))return null; return d.getSourceFile().fileName.slice(root.length+1)+'::'+checker.getFullyQualifiedName(s).replace(/^"[^"]+"\./,'');}
 for(const f of program.getSourceFiles().filter(f=>f.fileName.startsWith(root+'/')&&!f.fileName.includes('/node_modules/'))){
 const diagnostics=program.getSemanticDiagnostics(f); for(const d of diagnostics.filter(d=>[2304,2305,2306,2339,2459,2614,2724,2551,2307].includes(d.code))){if(d.start===undefined)continue; const line=f.getLineAndCharacterOfPosition(d.start).line+1; broken.push({path:f.fileName.slice(6),line,code:d.code,message:ts.flattenDiagnosticMessageText(d.messageText," "),token:f.text.slice(d.start,d.start+d.length),source:f.text.split(/\r?\n/)[line-1]?.trim()});} for(const d of diagnostics.filter(d=>[2307,2792,7016,2304,6305].includes(d.code))) gaps.push(f.fileName.slice(6)+': '+ts.flattenDiagnosticMessageText(d.messageText,' '));
 function visit(n){if(ts.isIdentifier(n)){const k=key(checker.getSymbolAtLocation(n));if(k)references.push({...loc(n),key:k,text:n.text});}if((ts.isFunctionDeclaration(n)||ts.isMethodDeclaration(n)||ts.isVariableDeclaration(n))&&n.name&&ts.isIdentifier(n.name)){const s=checker.getSymbolAtLocation(n.name), k=key(s); if(k)symbols.set(k,{...loc(n),symbol:n.name.text,text:n.getText(),type:checker.typeToString(checker.getTypeAtLocation(n.name),n,ts.TypeFormatFlags.NoTruncation)});}
 if(ts.isCallExpression(n)){const target=ts.isPropertyAccessExpression(n.expression)?n.expression.name:n.expression;const k=key(checker.getSymbolAtLocation(target));if(k){const l=loc(n);const errors=diagnostics.filter(d=>[2345,2554,2555,2769,2575].includes(d.code)&&d.start>=n.getStart()&&d.start<n.end);calls.push({...l,key:k,text:n.getText(),errors:errors.map(d=>({code:d.code,message:ts.flattenDiagnosticMessageText(d.messageText,' ')}))});}}
 ts.forEachChild(n,visit); } visit(f);
 } } return {symbols,references,calls:[...new Map(calls.map(c=>[JSON.stringify(c),c])).values()],broken:[...new Map(broken.map(c=>[JSON.stringify(c),c])).values()],gaps};
}
const a=index(input.base),b=index(input.head),changed=new Set(input.changed), findings=[],test_coverage=[];
const isTest=f=>!/(^|\/)(fixtures?|__fixtures__|mocks?|__mocks__|snapshots?|__snapshots__)(\/|$)/i.test(f)&&/(\.(test|spec)\.[cm]?tsx?$|(^|\/)(__tests__|tests?)\/)/i.test(f);
for(const [key,s] of b.symbols){if(a.symbols.get(key)?.text===s.text||isTest(s.path))continue;
 const old=a.calls.filter(c=>c.key===key); const current=b.calls.filter(c=>c.key===key);
 for(const c of current){// Only match unique, unchanged call expressions within the same file.
 const previousMatches=old.filter(o=>o.path===c.path&&o.text===c.text);
 const currentMatches=current.filter(o=>o.path===c.path&&o.text===c.text);
 if(!c.errors.length)continue;
 if(previousMatches.length!==1||currentMatches.length!==1){
   b.gaps.push(c.path+':'+c.line+': ambiguous or changed call expression for '+s.symbol);
   continue;
 }
 if(previousMatches[0].errors.length)continue;findings.push({rule:'Call compatibility',confidence:'Evidence',path:c.path,line:c.line,revision:input.head_sha,symbol:s.symbol,before:a.symbols.get(key)?.type,after:s.type,call:c.text,message:c.errors[0].message,code:c.errors[0].code,declaration:{path:s.path,line:s.line}});}
 const refs=[...new Map(current.filter(c=>isTest(c.path)).sort((x,y)=>Number(changed.has(y.path))-Number(changed.has(x.path))||x.path.localeCompare(y.path)||x.line-y.line).map(c=>[c.path,{path:c.path,line:c.line,changed:changed.has(c.path)}])).values()].slice(0,3);
 test_coverage.push({path:s.path,symbol:s.symbol,status:refs.length?'referenced':'no_reference',tests:refs});
}
for(const [key,s] of a.symbols){if(b.symbols.has(key)||isTest(s.path))continue;
 const old=a.calls.filter(c=>c.key===key);
 const candidates=[...b.symbols.entries()].filter(([k,t])=>!a.symbols.has(k)&&t.text.replace(t.symbol,'$NAME')===s.text.replace(s.symbol,'$NAME'));
 const rename=candidates.length===1?candidates[0][1].symbol:null;
 for(const c of a.references.filter(r=>r.key===key)){const lines=(input.base[c.path]||'').split(/\r?\n/); const source=lines[c.line-1]?.trim();
 for(const d of b.broken.filter(d=>d.path===c.path&&c.text===d.token&& (d.source===source || a.references.filter(r=>r.path===c.path&&r.text===c.text).every(r=>r.key===key))&&d.token&& !a.broken.some(o=>o.path===d.path&&o.token===d.token&&o.code===d.code))){findings.push({rule:'Removed symbol reference',confidence:'Evidence',path:d.path,line:d.line,revision:input.head_sha,symbol:s.symbol,message:d.message,code:d.code,declaration:{path:s.path,line:s.line,revision:input.base_sha},...(rename?{possible_replacement:rename}:{})});}}
 const refs=[...new Map(old.filter(c=>isTest(c.path)).sort((x,y)=>Number(changed.has(y.path))-Number(changed.has(x.path))).map(c=>[c.path,{path:c.path,line:c.line,changed:changed.has(c.path)}])).values()].slice(0,3);
 test_coverage.push({path:s.path,symbol:s.symbol,status:refs.length?'referenced':'no_reference',tests:refs,revision:input.base_sha});
}
const unique=[...new Map(findings.map(f=>[JSON.stringify(f),f])).values()]; findings.splice(0,findings.length,...unique);
const gaps=[...new Set([...a.gaps,...b.gaps,...input.gaps])];console.log(JSON.stringify({version:2,engine:'typescript-checker',base:input.base_sha,head:input.head_sha,decision:findings.length?'review':gaps.length?'incomplete':'no_detected_breakage',incomplete:!!gaps.length,analysis_gaps:gaps,findings,test_coverage,next_actions:[...(findings.length?['Fix flagged call sites']:[]),...(test_coverage.some(t=>t.status==='no_reference')?['Add or identify tests for unreferenced symbols']:[]),...(gaps.length?['Resolve analysis gaps']:[])]}));
