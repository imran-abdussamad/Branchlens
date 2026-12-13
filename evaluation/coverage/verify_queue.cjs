// Cross-check the additional sites with plain TypeScript, outside BranchLens.
// Run from the checkout root after installing the locked compiler and queue pack.
const {execFileSync} = require('node:child_process');
const path = require('node:path');
const ts = require('../../vendor/node_modules/typescript/lib/typescript.js');
const cases = require('../step2/manifest.json');
const sites = require('./supplement.json');
const project = cases[14];
const root = path.join(__dirname, 'packs', 'queue');
function git(...args) {
  return execFileSync('git', ['-C', project.repo, ...args], {encoding: 'utf8'});
}

function check(revision) {
  const files = new Map();
  const paths = git('ls-tree', '-r', '--name-only', revision, 'source', 'test');
  for (const name of paths.split('\n').filter(name => name.endsWith('.ts'))) {
    files.set(path.join(root, name), git('show', revision + ':' + name));
  }
  const options = {
    target: ts.ScriptTarget.ESNext, module: ts.ModuleKind.NodeNext,
    strict: true, noEmit: true, skipLibCheck: true
  };
  const host = ts.createCompilerHost(options);
  const {readFile, fileExists, directoryExists} = host;
  host.readFile = f => files.get(f) ?? readFile(f);
  host.fileExists = f => files.has(f) || fileExists(f);
  host.directoryExists = d => [...files.keys()].some(f => f.startsWith(d+'/')) || directoryExists(d);
  const program = ts.createProgram([...files.keys()], options, host);
  const missing = program.getSemanticDiagnostics().filter(d => d.code === 2339 || d.code === 2551);
  return sites.filter(site => missing.some(d => d.file?.fileName === path.join(root, site.path)
    && d.file.getLineAndCharacterOfPosition(d.start).line+1 === site.line)).length;
}
const before = check(project.base);
const after = check(project.head);
console.log({sites: sites.length, before, after});
if (!sites.length || before || after !== sites.length) process.exitCode = 1;
