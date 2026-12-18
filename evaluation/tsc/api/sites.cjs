// Map independent tsc locations to the innermost call that receives the bad argument.
const ts = require('../../../vendor/node_modules/typescript');
const fs = require('node:fs');
const path = require('node:path');
const rows = JSON.parse(fs.readFileSync('tsc-work/reference.json')).frozen;
const row = rows.find(r => r.pr.endsWith('/827'));
const files = new Map();
const sites = [];
for (const d of row.added.filter(d => d.code === 2322)) {
  if (!files.has(d.path)) {
    const text = fs.readFileSync(path.join('tsc-work/source',row.head,d.path),'utf8');
    files.set(d.path,ts.createSourceFile(d.path,text,ts.ScriptTarget.Latest,true));
  }
  const file = files.get(d.path);
  const offset = file.getPositionOfLineAndCharacter(d.line-1,d.column-1);
  let node = ts.getTokenAtPosition(file,offset);
  while (node && !ts.isCallExpression(node)) node = node.parent;
  sites.push({path:d.path, diagnostic:d.line, callee:node?.expression.getText(),
    line:node && file.getLineAndCharacterOfPosition(node.getStart()).line+1});
}
console.log(JSON.stringify(sites,null,2));
