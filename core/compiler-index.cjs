'use strict';
// Build a compiler index from virtual Git snapshot files. Never execute project code.
const ts = require('../vendor/typescript.cjs');
const p = require('path').posix;

function index(files, dependencies = {}){
 files={...dependencies,...files};
 const root='/repo', map=new Map(Object.entries(files).map(([k,v])=>[root+'/'+k,v]));
 const dirs=new Set(['/repo']); for(const f of map.keys()) for(let d=p.dirname(f);d!=='/';d=p.dirname(d)) dirs.add(d);
 const filesByDir=new Map(), dirsByDir=new Map();
 function append(m,k,v){if(!m.has(k))m.set(k,[]);m.get(k).push(v);}
 for(const f of map.keys())append(filesByDir,p.dirname(f),p.basename(f));
 for(const d of dirs)append(dirsByDir,p.dirname(d),p.basename(d));
 const sys={...ts.sys,fileExists:f=>map.has(f),readFile:f=>map.get(f),directoryExists:d=>dirs.has(d),getCurrentDirectory:()=>root,readDirectory:(d,ext,exclude,include,depth)=>ts.matchFiles(d,ext,exclude,include,true,root,depth,x=>({files:filesByDir.get(x)||[],directories:dirsByDir.get(x)||[]}),x=>x),getDirectories:d=>(dirsByDir.get(d)||[]).map(x=>p.join(d,x)),realpath:f=>f};
 const defaults={noEmit:true,strict:true,target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.NodeNext,moduleResolution:ts.ModuleResolutionKind.NodeNext};
 const configs=[...map.keys()].filter(f=>/\/tsconfig(?:\.[^/]+)?\.json$/.test(f));
 const projects=[], gaps=[], symbols=new Map(), calls=new Map(), broken=new Map(), references=new Map();
 function record(map,row){map.set(JSON.stringify(row),row);}
 for(const config of configs){const c=ts.readConfigFile(config,sys.readFile); const parsed=ts.parseJsonConfigFileContent(c.config||{},sys,p.dirname(config),{},config); gaps.push(...[c.error,...parsed.errors].filter(Boolean).map(d=>config+': '+ts.flattenDiagnosticMessageText(d.messageText,' '))); projects.push({options:{...parsed.options,noEmit:true},roots:parsed.fileNames,references:parsed.projectReferences});}
 if(!configs.length)projects.push({options:defaults,roots:[...map.keys()].filter(f=>/\.(?:ts|tsx|mts|cts)$/.test(f))});
 for(const {options,roots,references:projectReferences} of projects){
 const host=ts.createCompilerHost(options); const lib=host.getDefaultLibLocation(); const read=host.readFile, exists=host.fileExists;
 // Only direct bundled declaration files may fall back to the real filesystem.
 const isLib=f=>p.dirname(f)===lib && /^lib(?:\.[a-z0-9.]+)?\.d\.ts$/.test(p.basename(f));
 Object.assign(host,sys,{useSourceOfProjectReferenceRedirect:()=>true,useCaseSensitiveFileNames:()=>true,readFile:f=>map.get(f)??(isLib(f)?read(f):undefined),fileExists:f=>map.has(f)||(isLib(f)&&exists(f)),directoryExists:d=>dirs.has(d)||d===lib,getSourceFile(f,l){const s=this.readFile(f);return s===undefined?undefined:ts.createSourceFile(f,s,l,true);}});
 const program=ts.createProgram({rootNames:roots,options,host,projectReferences}), checker=program.getTypeChecker();
 gaps.push(...[...program.getOptionsDiagnostics(),...program.getGlobalDiagnostics()].map(d=>ts.flattenDiagnosticMessageText(d.messageText," ")));
 const loc=n=>({path:n.getSourceFile().fileName.slice(root.length+1),line:n.getSourceFile().getLineAndCharacterOfPosition(n.getStart()).line+1});
 function key(s){if(!s)return null;if(s.flags&ts.SymbolFlags.Alias){try{s=checker.getAliasedSymbol(s)}catch{return null}} const d=s.valueDeclaration||s.declarations?.[0]; if(!d||!d.getSourceFile().fileName.startsWith(root+'/'))return null; return d.getSourceFile().fileName.slice(root.length+1)+'::'+checker.getFullyQualifiedName(s).replace(/^"[^"]+"\./,'');}
 for(const f of program.getSourceFiles().filter(f=>f.fileName.startsWith(root+'/')&&!f.fileName.includes('/node_modules/'))){
 const diagnostics=program.getSemanticDiagnostics(f); const sourceLines=f.text.split(/\r?\n/); const callDiagnostics=diagnostics.filter(d=>[2345,2554,2555,2769,2575].includes(d.code)); for(const d of diagnostics.filter(d=>[2304,2305,2306,2339,2459,2614,2724,2551,2307].includes(d.code))){if(d.start===undefined)continue; const line=f.getLineAndCharacterOfPosition(d.start).line+1; record(broken,{path:f.fileName.slice(6),line,code:d.code,message:ts.flattenDiagnosticMessageText(d.messageText," "),token:f.text.slice(d.start,d.start+d.length),source:sourceLines[line-1]?.trim()});} for(const d of diagnostics.filter(d=>[2307,2792,7016,2304,6305].includes(d.code))) gaps.push(f.fileName.slice(6)+': '+ts.flattenDiagnosticMessageText(d.messageText,' '));
 function visit(n){if(ts.isIdentifier(n)){const k=key(checker.getSymbolAtLocation(n));if(k)record(references,{...loc(n),key:k,text:n.text});}if((ts.isFunctionDeclaration(n)||ts.isMethodDeclaration(n)||ts.isVariableDeclaration(n))&&n.name&&ts.isIdentifier(n.name)){const s=checker.getSymbolAtLocation(n.name), k=key(s); if(k)symbols.set(k,{...loc(n),symbol:n.name.text,text:n.getText(),type:checker.typeToString(checker.getTypeAtLocation(n.name),n,ts.TypeFormatFlags.NoTruncation)});}
 if(ts.isCallExpression(n)){const target=ts.isPropertyAccessExpression(n.expression)?n.expression.name:n.expression;const k=key(checker.getSymbolAtLocation(target));if(k){const l=loc(n);const errors=callDiagnostics.filter(d=>d.start>=n.getStart()&&d.start<n.end);record(calls,{...l,key:k,text:n.getText(),errors:errors.map(d=>({code:d.code,message:ts.flattenDiagnosticMessageText(d.messageText,' ')}))});}}
 ts.forEachChild(n,visit); } visit(f);
 } } return {symbols,references:[...references.values()],calls:[...calls.values()],broken:[...broken.values()],gaps};
}

module.exports = { index };
