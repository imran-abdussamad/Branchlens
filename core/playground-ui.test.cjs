'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const script=fs.readFileSync(require('node:path').join(__dirname,'../playground.html'),'utf8').match(/<script>([\s\S]*?)<\/script>/)[1];
function setup(fetch){
 const nodes=new Map();
 class Node{
  constructor(){this.children=[];this.textContent='';this.attributes={};}
  append(...children){this.children.push(...children);}
  replaceChildren(...children){this.children=children;}
  addEventListener(name,fn){this[name]=fn;}
  setAttribute(name,value){this.attributes[name]=value;}
 }
 const get=id=>{if(!nodes.has(id))nodes.set(id,new Node());return nodes.get(id);};
 const document={querySelector:get,createElement:()=>new Node(),getElementById:id=>get('#'+id)};
 const context=vm.createContext({document,fetch});
 vm.runInContext(script,context);
 return {get,render:report=>{context.report=report;vm.runInContext('renderReport(report)',context);}};
}
const report={decision:'review',incomplete:false,analysis_gaps:[],next_actions:['Fix flagged call sites'],findings:[{rule:'Call compatibility',symbol:'f',path:'caller.ts',line:2,code:2554,message:'<img src=x onerror=alert(1)>',before:'(x: number)',after:'(x: number, y: string)',call:'f(1)'}]};
function texts(node){return [node.textContent,...node.children.flatMap(texts)].join(' ');}
test('finding cards preserve compiler evidence and raw JSON as text',()=>{
 const ui=setup();ui.render(report);
 const content=texts(ui.get('#findings'));
 for(const expected of ['caller.ts:2','TS2554','Previous signature','Updated signature','f(1)',report.findings[0].message])assert.ok(content.includes(expected));
 assert.equal(ui.get('#output').textContent,JSON.stringify(report,null,2));
 assert.equal(ui.get('#raw').open,false);
 assert.equal(ui.get('#results').hidden,false);
});
test('incomplete report warns even when findings exist; next report clears stale findings',()=>{
 const ui=setup();ui.render({...report,incomplete:true,analysis_gaps:['Missing dependency']});
 assert.match(texts(ui.get('#report-summary')), /Analysis is incomplete/);
 assert.match(texts(ui.get('#gaps')), /Missing dependency/);
 ui.render({...report,decision:'no_detected_breakage',findings:[],next_actions:[]});
 assert.doesNotMatch(texts(ui.get('#findings')), /TS2554/);
 assert.equal(ui.get('#gaps').children.length,0);
 assert.match(texts(ui.get('#report-summary')), /No detected breakage/);
});
test('busy response restores controls and hides stale results',async()=>{
 let resolve;
 const ui=setup(()=>new Promise(r=>{resolve=r;}));
 ui.render(report);
 const pending=ui.get('#form').submit({preventDefault(){}});
 assert.equal(ui.get('#run').disabled,true);
 assert.equal(ui.get('#results').hidden,true);
 resolve({ok:false,status:429});
 await pending;
 assert.match(ui.get('#status').textContent,/busy/);
 assert.equal(ui.get('#run').disabled,false);
 assert.equal(ui.get('#form').attributes['aria-busy'],'false');
});
