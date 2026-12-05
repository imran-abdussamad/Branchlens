'use strict';

// Compare compiler indexes; no filesystem or compiler dependency.
function compare(a, b, input) {
const changed=new Set(input.changed), findings=[],test_coverage=[], matchingGaps=[];
function group(rows, key) {
 const result=new Map();
 for(const row of rows){const k=key(row);if(!result.has(k))result.set(k,[]);result.get(k).push(row);}
 return result;
}
const oldCalls=group(a.calls,c=>c.key), newCalls=group(b.calls,c=>c.key);
const oldRefs=group(a.references,r=>r.key);
const refTokens=group(a.references,r=>JSON.stringify([r.path,r.text]));
const newBroken=group(b.broken,d=>JSON.stringify([d.path,d.token]));
const oldBroken=new Set(a.broken.map(d=>JSON.stringify([d.path,d.token,d.code])));
const isTest=f=>!/(^|\/)(fixtures?|__fixtures__|mocks?|__mocks__|snapshots?|__snapshots__)(\/|$)/i.test(f)&&/(\.(test|spec)\.[cm]?tsx?$|(^|\/)(__tests__|tests?)\/)/i.test(f);
for(const [key,s] of b.symbols){if(a.symbols.get(key)?.text===s.text||isTest(s.path))continue;
 const old=(oldCalls.get(key)||[]); const current=(newCalls.get(key)||[]);
 for(const c of current){// Only match unique, unchanged call expressions within the same file.
 const previousMatches=old.filter(o=>o.path===c.path&&o.text===c.text);
 const currentMatches=current.filter(o=>o.path===c.path&&o.text===c.text);
 if(!c.errors.length)continue;
 if(previousMatches.length!==1||currentMatches.length!==1){
   matchingGaps.push(c.path+':'+c.line+': ambiguous or changed call expression for '+s.symbol);
   continue;
 }
 if(previousMatches[0].errors.length)continue;findings.push({rule:'Call compatibility',confidence:'Evidence',path:c.path,line:c.line,revision:input.head_sha,symbol:s.symbol,before:a.symbols.get(key)?.type,after:s.type,call:c.text,message:c.errors[0].message,code:c.errors[0].code,declaration:{path:s.path,line:s.line}});}
 const refs=[...new Map(current.filter(c=>isTest(c.path)).sort((x,y)=>Number(changed.has(y.path))-Number(changed.has(x.path))||x.path.localeCompare(y.path)||x.line-y.line).map(c=>[c.path,{path:c.path,line:c.line,changed:changed.has(c.path)}])).values()].slice(0,3);
 test_coverage.push({path:s.path,symbol:s.symbol,status:refs.length?'referenced':'no_reference',tests:refs});
}
for(const [key,s] of a.symbols){if(b.symbols.has(key)||isTest(s.path))continue;
 const old=(oldCalls.get(key)||[]);
 const candidates=[...b.symbols.entries()].filter(([k,t])=>!a.symbols.has(k)&&t.text.replace(t.symbol,'$NAME')===s.text.replace(s.symbol,'$NAME'));
 const rename=candidates.length===1?candidates[0][1].symbol:null;
 for(const c of (oldRefs.get(key)||[])){const lines=(input.base[c.path]||'').split(/\r?\n/); const source=lines[c.line-1]?.trim();
 for(const d of (newBroken.get(JSON.stringify([c.path,c.text]))||[]).filter(d=> (d.source===source || (refTokens.get(JSON.stringify([c.path,c.text]))||[]).every(r=>r.key===key))&&d.token&& !oldBroken.has(JSON.stringify([d.path,d.token,d.code])))){findings.push({rule:'Removed symbol reference',confidence:'Evidence',path:d.path,line:d.line,revision:input.head_sha,symbol:s.symbol,message:d.message,code:d.code,declaration:{path:s.path,line:s.line,revision:input.base_sha},...(rename?{possible_replacement:rename}:{})});}}
 const refs=[...new Map(old.filter(c=>isTest(c.path)).sort((x,y)=>Number(changed.has(y.path))-Number(changed.has(x.path))).map(c=>[c.path,{path:c.path,line:c.line,changed:changed.has(c.path)}])).values()].slice(0,3);
 test_coverage.push({path:s.path,symbol:s.symbol,status:refs.length?'referenced':'no_reference',tests:refs,revision:input.base_sha});
}

return { findings, test_coverage, matchingGaps };
}

module.exports = { compare };
