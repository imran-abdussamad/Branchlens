# Real pull-request accuracy evaluation

## Purpose

The six-case `benchmark_core.py` script is a synthetic smoke test. It is not evidence that BranchLens is accurate on production repositories. Release accuracy must be measured against real pull requests whose expected outcomes were labelled independently of BranchLens.

## Corpus design

Build a locked holdout corpus before tuning the analyzer against it.

Recommended starting scope:

- At least 50 real TypeScript pull requests from at least 10 unrelated repositories.
- At least 200 independently adjudicated expected call-site outcomes.
- Include both breaking and non-breaking changes. Include pull requests where the correct expected finding set is empty.
- Cover supported compiler configurations, aliases, re-exports, overloads, changed declarations, coordinated renames, pre-existing diagnostics, nested TypeScript projects and ambiguous call sites.
- Sample chronologically or randomly from a declared time window. Do not select cases because BranchLens already succeeds on them.
- Split calibration and holdout data by repository, not merely by pull request, to reduce leakage from repeated code patterns.

These are minimum corpus-design recommendations, not a guarantee of statistical power. Report the actual corpus composition and limitations.

## Independent labelling

1. Freeze each pull request's immutable base and head commit SHA.
2. Have reviewers inspect the diff and affected call sites without seeing BranchLens output.
3. Record the expected exact finding tuple: `path`, `line`, and `rule`.
4. Have a second reviewer independently label the same cases.
5. Adjudicate disagreements and retain a short rationale for each final label.
6. Record whether each case is in the supported product scope. Unsupported cases must not be silently dropped; report them separately as scope exclusions.

An empty `expected` list is meaningful: it asserts that the pull request should produce no finding under the documented rules.

## Manifest format

The evaluator accepts a JSON array. Each `repo` value is a local path to a trusted checkout containing both immutable commits. Do not put private source code, credentials, or private repository URLs in the manifest.

```json
[
  {
    "repo": "/controlled/corpus/repository-one",
    "base": "0123456789abcdef0123456789abcdef01234567",
    "head": "89abcdef0123456789abcdef0123456789abcdef",
    "expected": [
      {
        "path": "src/checkout.ts",
        "line": 42,
        "rule": "Call compatibility"
      }
    ]
  },
  {
    "repo": "/controlled/corpus/repository-two",
    "base": "1123456789abcdef0123456789abcdef01234567",
    "head": "99abcdef0123456789abcdef0123456789abcdef",
    "expected": []
  }
]
```

The SHA values above are format examples only. Replace them with real full commit SHAs present in each local checkout.

## Run the evaluation

From the BranchLens checkout, with the required Python and Node versions available:

```sh
python evaluate_accuracy.py /controlled/corpus/holdout.json --require-release-precision
```

The evaluator reports exact-site true positives, false positives and false negatives, micro-averaged precision and recall, incomplete-analysis abstentions, analysis gaps, and per-case execution time. It also reports two-sided 95% Wilson score intervals for precision and recall.

The current automated precision gate requires the exact, unrounded point estimate to be strictly greater than 90%. The confidence interval is reported to show uncertainty; a high point estimate from a small corpus is not strong evidence. Review the interval width and lower bound, corpus size, repository diversity and error categories before approving release.

## Release review checklist

- [ ] Corpus provenance and sampling window documented.
- [ ] Calibration and locked holdout repositories separated.
- [ ] Expected labels independently reviewed and disagreements adjudicated.
- [ ] Positive and negative cases represented.
- [ ] Supported and unsupported configurations reported separately.
- [ ] Exact-site precision exceeds 90% on the locked holdout.
- [ ] Recall, abstentions, confidence intervals and per-case gaps reviewed.
- [ ] False positives and false negatives manually categorized.
- [ ] No holdout cases were used to tune the release candidate.
- [ ] Evaluation manifest and results retained in controlled storage with appropriate repository access controls.

Do not claim real-world accuracy from synthetic benchmark results, targeted CI success, or a small hand-picked set of pull requests.
