// Independent screening pass with TypeScript 5.9.3. Read only virtual snapshots.
const ts=require('./reference/node_modules/typescript'),fs=require('fs');
const options={strict:true,target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.NodeNext,
 moduleResolution:ts.ModuleResolutionKind.NodeNext,skipLibCheck:true,noEmit:true,jsx:ts.JsxEmit.ReactJSX,types:[]};
const shared=new Map();
function check(files){
 const host=ts.createCompilerHost(options);
 const lib=host.getDefaultLibLocation()+'/', dirs=new Set(['/src']);
 for (const key of Object.keys(files)) {
  let d=key;
  while(d.includes('/')) {d=d.slice(0,d.lastIndexOf('/'));dirs.add(d);}
 }
 const read=host.readFile;
 host.getCurrentDirectory=()=>'/src';
 host.directoryExists=d=>dirs.has(d);
 host.getDirectories=()=>[];
 host.realpath=p=>p;
 host.fileExists=p=>Object.hasOwn(files,p);
 host.readFile=p=>files[p]??(p.startsWith(lib)&&/^lib[.\w-]*\.d\.ts$/.test(p.slice(lib.length))?read(p):undefined);
 host.getSourceFile=(p,v)=>{
  if(shared.has(p))return shared.get(p);
  const content=host.readFile(p);
  if(content===undefined)return;
  const f=ts.createSourceFile(p,content,v,true);
  if(p.startsWith(lib))shared.set(p,f);
  return f;
 };
 const program=ts.createProgram(Object.keys(files).filter(p=>/\.[cm]?tsx?$/.test(p)),options,host);
 const rows=[];
 for(const d of program.getSemanticDiagnostics()){
  if(!d.file || d.start===undefined || !d.file.fileName.startsWith('/src/')) continue;
  const path=d.file.fileName, line=d.file.getLineAndCharacterOfPosition(d.start).line+1;
  const src=d.file.text.split('\n')[line-1].trim();
  rows.push({path:path.slice(5),line,src,code:d.code,msg:ts.flattenDiagnosticMessageText(d.messageText,' ').slice(0,150)});
 }
 return rows;
}
require('readline').createInterface({input:process.stdin}).on('line',line=>{
 const [a,b]=JSON.parse(line);
 const before=check(a), after=check(b);
 const added=after.filter(d=>{
  const i=before.findIndex(o=>o.path===d.path&&o.code===d.code&&o.src===d.src);
  if(i<0)return true;before.splice(i,1);return false;
 });
 console.log(JSON.stringify(added));
});
