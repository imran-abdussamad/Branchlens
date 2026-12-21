# BranchLens

Git-aware change-impact analysis for TypeScript.

## Start with GitHub Actions

Use a disposable GitHub-hosted Ubuntu runner. Vendor a reviewed BranchLens release (including its Dockerfile, .dockerignore and vendor lockfile) under `.branchlens/` on your protected default branch. Copy [the workflow](ci/branchlens.yml) to `.github/workflows/branchlens.yml`. Review changes to both paths as privileged infrastructure.

Open a pull request and inspect the BranchLens job summary and three-day JSON artifact. The workflow needs only read access to contents. It builds from trusted code and passes Git data into a network-disabled, disposable container on your runner. No hosted account is required. Findings are advisory. A failed job or incomplete analysis requires manual review.

On public repositories the Action defaults to fetching SHA-512-pinned package archives from the public npm registry for supported npm and pnpm locks. Set `with: {dependencies: 'off'}` on the BranchLens step to skip those requests. Private, internal and unknown repository visibility skip them automatically. See [the coverage limits](CORE.md#action-dependency-coverage) and [the registry boundary](SECURITY.md#public-action-registry-access).

For large graphs or projects without lockfiles, [provision approved declaration snapshots](CORE.md#trusted-declaration-snapshots). Set `with: {dependencies: snapshots}` for offline snapshot review, including on private repositories.

Upgrading from an earlier template? Replace the installed workflow too. PR comments and follow-up tracking are disabled. The selected-tests template now only recommends tests in the report. Install just one template. Local CLI, MCP and GitLab integrations require a separate trusted environment.

Hosted GitHub App reviews are optional and require a separate gVisor execution host. See [deployment and staging requirements](SECURITY.md) before enabling them.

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
npm ci --prefix vendor --ignore-scripts --no-audit --no-fund
python branchlens.py --repo /path/to/repository preflight --base HEAD --working-tree
```

The working-tree mode considers tracked changes only. For committed revisions use `--base BASE --head HEAD` instead.

## Verification

```sh
python -m unittest discover -v
python benchmark_core.py
```

The six synthetic cases are smoke tests. See the [37-PR evaluation](evaluation/tsc/README.md#reliability-gate) and [independent review pool](evaluation/review/README.md) for coverage, precision and recall evidence. The coverage and precision gates are still failing.

## Design boundaries

- Static analysis only; project code is not executed.
- Test references are not runtime coverage measurements.
- Use separate revision inputs or approved snapshots for dependency changes. Legacy shared installations leave a coverage gap.
- Missing generated declarations and other resolution gaps limit analysis completeness.
- Findings are advisory, not a guarantee that a change is safe.

See [CORE.md](CORE.md) for detailed configuration, project resolution, limitations and release criteria.

## Release criteria

Run `python evaluate_accuracy.py manifest.json --require-release-precision` on independently labelled cases. Passing requires at least 20 labelled predictions (true positives plus false positives) and a two-sided 95% Wilson lower bound strictly above 90%. An empty prediction set has undefined precision and fails. Even 20 correct out of 20 falls short. The first perfect count to clear the bound is 35 out of 35.

The report includes raw counts, Wilson interval, recall and abstention rate. Incomplete and failed analyses count toward abstentions even if they return findings. Findings in one PR can be correlated, so review the diversity of positive PRs separately. A numerical pass alone does not establish release readiness.

See the [prospective on-disk compiler sample](evaluation/tsc/README.md) for the frozen PR list, dependency modes, exclusions and results.
