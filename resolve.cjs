// Resolve imports using only the files committed to this Git revision.
const fs = require('node:fs');
const path = require('node:path').posix;
const ts = require('./vendor/typescript.cjs');
const {files, configs, imports} = JSON.parse(fs.readFileSync(0, 'utf8'));
const root = '/repository';
const absolute = p => path.join(root,p);
const names = new Set(files.map(absolute));
const contents = new Map(Object.entries(configs).map(([p,s])=>[absolute(p),s]));
const packages = new Map();
for (const [file,text] of contents) {
  if (path.basename(file)!=='package.json') continue;
  try {
    const pkg=JSON.parse(text);
    if (typeof pkg.name==='string') packages.set(pkg.name,packages.has(pkg.name)?null:path.dirname(file));
  } catch { /* Invalid manifests cannot resolve an import. */ }
}
const directories=new Set();
for (const name of names) {
  for(let dir=path.dirname(name); !directories.has(dir); dir=path.dirname(dir)){
    directories.add(dir);
    if(dir==='/')break;
  }
}
function physical(p) {
  const marker=root+'/node_modules/';
  if(!p.startsWith(marker))return p;
  const parts=p.slice(marker.length).split('/');
  const name=parts.splice(0,parts[0].startsWith('@')?2:1).join('/');
  const dest=packages.get(name);
  return dest?path.join(dest,...parts):p;
}
const host={
  fileExists:p=>names.has(physical(p)),
  readFile:p=>contents.get(physical(p)),
  directoryExists:p=>p===root+'/node_modules'||p.startsWith(root+'/node_modules/@')&&p.split('/').length===4||directories.has(physical(p)),
  realpath:physical,
  readDirectory:()=>[],useCaseSensitiveFileNames:true
};
const options=new Map();
function settings(file){
  for(let dir=path.dirname(file); dir.startsWith(root); dir=path.dirname(dir)){
    for(const cfg of ['tsconfig.json','jsconfig.json']){
      const at=path.join(dir,cfg);
      if(!contents.has(at))continue;
      if(!options.has(at)){
        const parsed=ts.readConfigFile(at,host.readFile);
        const result=ts.parseJsonConfigFileContent(parsed.config||{},host,dir,{},at);
        options.set(at,result.options);
      }
      return options.get(at);
    }
  }
  return {};
}
const result=imports.map(([caller,spec,kind])=>{
  const file=absolute(caller);
  const opts={moduleResolution:ts.ModuleResolutionKind.Bundler,...settings(file)};
  const resolved=ts.resolveModuleName(spec,file,opts,host,undefined,undefined,kind==='requires'?ts.ModuleKind.CommonJS:ts.ModuleKind.ESNext).resolvedModule;
  if(!resolved)return null;
  const concrete=physical(resolved.resolvedFileName);
  return names.has(concrete)?path.relative(root,concrete):null;
});
process.stdout.write(JSON.stringify(result));
