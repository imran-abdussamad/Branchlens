# BranchLens

Git-aware change-impact analysis for TypeScript.

## Problem

A change to a function signature can introduce errors in callers that were not edited in the same pull request. BranchLens compares compiler-resolved calls and diagnostics across Git revisions to surface these potential regressions.

## How it works

1. Compare the base and target Git snapshots.
2. Resolve TypeScript declarations and call sites using the compiler API.
3. Identify newly introduced diagnostics associated with changed declarations.
4. Report affected locations and explicit analysis gaps.

The same experimental core supports the Python CLI, MCP preflight and GitHub Actions backstop.

## Try the core

From the BranchLens checkout, with Python, Node.js and Git available:

```sh
python branchlens.py --repo /path/to/repository preflight --base HEAD --working-tree
```

The working-tree mode considers tracked changes only. For committed revisions use `--base BASE --head HEAD` instead.

## Verification

```sh
python -m unittest discover -v
python benchmark_core.py
```

The benchmark contains six synthetic cases. These are smoke tests, not evidence of real-world precision or recall.

## Design boundaries

- Static analysis only; project code is not executed.
- Test references are not runtime coverage measurements.
- Installed dependency declarations may be shared between revisions, so dependency-version changes are not verified.
- Missing generated declarations and other resolution gaps limit analysis completeness.
- Findings are advisory, not a guarantee that a change is safe.

See [CORE.md](CORE.md) for detailed configuration, project resolution, limitations and release criteria.

## Release criteria

Before claiming production-grade accuracy, validate against independently labelled real pull requests, report precision, recall and abstentions, and meet the documented precision target of greater than 90%.

With an independently labelled manifest, run `python evaluate_accuracy.py manifest.json --require-release-precision`. This prints exact-site counts, recall and abstentions and fails for undefined precision or precision at or below 90%. Corpus provenance and representativeness require separate review.
