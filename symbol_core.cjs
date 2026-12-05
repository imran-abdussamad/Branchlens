'use strict';

const fs = require('fs');
const { index } = require('./core/compiler-index.cjs');
const { compare } = require('./core/compare.cjs');

function analyze(input) {
  const base = index(input.base, input.dependencies);
  const head = index(input.head, input.dependencies);
  const comparison = compare(base, head, input);
  const findings = [...new Map(
    comparison.findings.map(f => [JSON.stringify(f), f])
  ).values()];
  const test_coverage = comparison.test_coverage;
  const gaps = [...new Set([
    ...base.gaps, ...head.gaps, ...comparison.matchingGaps, ...input.gaps
  ])];

  return {
    version: 2,
    engine: 'typescript-checker',
    base: input.base_sha,
    head: input.head_sha,
    decision: findings.length ? 'review' : gaps.length ? 'incomplete' : 'no_detected_breakage',
    incomplete: !!gaps.length,
    analysis_gaps: gaps,
    findings,
    test_coverage,
    next_actions: [
      ...(findings.length ? ['Fix flagged call sites'] : []),
      ...(test_coverage.some(t => t.status === 'no_reference')
        ? ['Add or identify tests for unreferenced symbols'] : []),
      ...(gaps.length ? ['Resolve analysis gaps'] : [])
    ]
  };
}

if (require.main === module) {
  const input = JSON.parse(fs.readFileSync(0, 'utf8'));
  console.log(JSON.stringify(analyze(input)));
}

module.exports = { analyze };
