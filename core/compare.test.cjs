'use strict';

const { test } = require('node:test');
const assert = require('node:assert/strict');
const { compare } = require('./compare.cjs');

const key = 'a.ts::f';
const symbol = (type) => ({
  path: 'a.ts', line: 1, symbol: 'f', text: type, type
});
const call = (text, line, errors = []) => ({
  key, path: 'b.ts', line, text, errors
});
const error = { code: 2345, message: 'Argument type mismatch' };
const snapshot = (type, calls) => ({
  symbols: new Map([[key, symbol(type)]]),
  calls, references: [], broken: [], gaps: []
});
const input = { changed: ['a.ts'], base: {}, base_sha: 'base', head_sha: 'head' };

test('new error is reported even when another call already fails', () => {
  const base = snapshot('string', [call('f(true)', 1, [error]), call("f('x')", 2)]);
  const head = snapshot('number', [call('f(true)', 1, [error]), call("f('x')", 2, [error])]);
  const result = compare(base, head, input);
  assert.equal(result.findings.length, 1);
  assert.equal(result.findings[0].line, 2);
  assert.equal(result.findings[0].code, 2345);
});

test('ambiguous matching returns gaps without mutating indexes', () => {
  const base = snapshot('string', [call("f('x')", 1), call("f('x')", 2)]);
  const head = snapshot('number', [call("f('x')", 1, [error]), call("f('x')", 2, [error])]);
  const before = structuredClone(head);
  const result = compare(base, head, input);
  assert.deepEqual(result.findings, []);
  assert.equal(result.matchingGaps.length, 2);
  assert.deepEqual(head, before);
  assert.deepEqual(compare(base, head, input), result);
});

test('removed reference lookup ignores same token in unrelated file', () => {
  const base = snapshot('string', []);
  base.references = [{key, path:'b.ts', line:1, text:'f'}];
  const head = {symbols:new Map(), calls:[], references:[], gaps:[],
    broken:[{path:'b.ts', line:1, token:'f', code:2304, source:'f()', message:'Missing f'},
            {path:'c.ts', line:1, token:'f', code:2304, source:'f()', message:'Missing f'}]};
  const result = compare(base, head, {...input, base:{'b.ts':'f()'}});
  assert.equal(result.findings.length, 1);
  assert.equal(result.findings[0].path, 'b.ts');
  base.broken = [head.broken[0]];
  assert.equal(compare(base, head, {...input, base:{'b.ts':'f()'}}).findings.length, 0);
});
