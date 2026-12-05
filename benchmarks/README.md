# Real-world validation protocol

Status: no independently reviewed cases yet. Do not interpret the synthetic smoke benchmark as production accuracy.

## Sampling

Start with 20 historical PRs across at least three TypeScript repositories, including safe changes and signature changes. Record selection criteria before inspecting BranchLens results. Keep unsupported and failed runs. A merged PR that fixes all callers is a negative control, not automatically a positive case. If creating a declaration-only intermediate revision, label it as a mutation experiment separately.

Candidate discovery sources (not ground truth):
- https://github.com/date-fns/date-fns/pull/3886 (time-zone support)
- https://github.com/date-fns/date-fns/pull/3885 (constructFrom fix)
- https://github.com/date-fns/date-fns/pull/4016 (isValid/toDate)
- https://github.com/microsoft/TypeScript-wiki/blob/main/Breaking-Changes.md (background taxonomy, not a labelled PR corpus)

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
