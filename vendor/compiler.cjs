'use strict';
// Resolve from the trusted tool directory only. Never use a project's compiler.
const ts = require('./node_modules/typescript/lib/typescript.js');
const pin = require('./package.json').dependencies.typescript;
if (ts.version !== pin || ts.ModuleKind.Node20 === undefined) {
  throw new Error('Install the pinned BranchLens compiler with npm ci --prefix vendor --ignore-scripts');
}
module.exports = ts;
