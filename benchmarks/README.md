# Real-world validation protocol

Status: no independently reviewed cases yet. Do not interpret the synthetic smoke benchmark as production accuracy.

## Sampling

Start with 20 historical PRs across at least three TypeScript repositories, including safe changes and signature changes. Record selection criteria before inspecting BranchLens results. Keep unsupported and failed runs. A merged PR that fixes all callers is a negative control, not automatically a positive case. If creating a declaration-only intermediate revision, label it as a mutation experiment separately.

## Initial candidate corpus

[candidates.json](candidates.json) records 20 verified merged PRs across date-fns (7), Zod (7), and TanStack Query (6), selected before running BranchLens. Selection used GitHub searches for merged PRs matching fix or breaking, including documentation-only controls and potential API changes. This is a convenience sample, not a random or representative population. PR base/head SHAs were captured from GitHub metadata; base is the reported PR base, not necessarily the historical merge base. Verify ancestry before scoring and record any corrections. Two earlier date-fns discovery links returned 404 and were not included. PR #4016 was open and excluded from the merged sample.

All records are candidates with null expected labels and reports. Do not treat null as an empty expected set. A reviewer must independently inspect the complete eligible scope and compare compiler diagnostics before seeing BranchLens output. A lack of positive cases requires additional sampling rather than a perfect precision claim.

## Review before scoring

Pin full base and head commit SHAs. Record PR URL, compiler version, dependency availability, reviewer and rationale. Independently inspect changed declarations and affected callers, checking base/head diagnostics without consulting BranchLens output. Review the entire eligible finding scope; otherwise keep the case unscored. Record expected head path, 1-based line, diagnostic code and symbol for each supported new error. Multiple identical tuples count as one site; same-line calls cannot be distinguished by this report schema. Preserve uncertain cases as candidates.

Run from the BranchLens root against a local clone of the upstream repository:

```sh
python branchlens.py --repo /path/to/upstream preflight --base BASE_SHA --head HEAD_SHA > report.json
```

No upstream package scripts are required by BranchLens. Missing dependencies can produce gaps; do not silently exclude them.

Create a JSON array of case records with id, status ("reviewed" or "candidate"), base, head, expected (array of path/line/code/symbol objects), reviewer, rationale, source URL, and report (the saved JSON object). Score with:

```sh
python benchmarks/evaluate.py manifest.json
```

Precision and recall are micro-averaged exact-site metrics, undefined when their denominators are zero. Incomplete reviewed cases still count known missed findings as false negatives; unreviewed or unexecuted cases are counted separately. Report case counts and gaps alongside scores. The release gate is greater than 90% precision on independently labelled real PRs; recall and abstentions must be disclosed. No release claim until the corpus is reviewed.

## Exploratory feasibility run

```sh
python benchmarks/run_candidates.py --output upstream-results.json
```

The upstream feasibility workflow saves results as an Actions artifact.
It fetches pinned Git snapshots without checking out upstream files or running
upstream package scripts, uses no installed upstream dependencies, bounds
fetch and analysis time, and records failures as well as completed reports.
Shallow fetching does not establish merge-base ancestry. These results are
exploratory, not a blind accuracy evaluation. Reviewers must not consult
the artifact before freezing their independent labels; anyone who has
seen results must disclose that and use a fresh held-out sample if needed.
