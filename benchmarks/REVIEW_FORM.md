# Independent reviewer worksheet

Do not open BranchLens benchmark reports before freezing your labels.
The reviewer must inspect the actual revisions, not infer labels from PR titles.
If you have seen findings for a case, disclose this and use a fresh held-out case.

## Pilot cases (from candidates.json)

- https://github.com/date-fns/date-fns/pull/4206
- https://github.com/colinhacks/zod/pull/6511
- https://github.com/TanStack/query/pull/12636

These are pilot reviews, not a substitute for the full corpus.

## Copy for each case

- Case ID / PR URL:
- Reviewer and date:
- Exact base and head SHAs:
- Historical merge-base verified (yes/no; evidence):
- TypeScript version:
- Dependency and generated declaration availability:
- Changed declarations and affected call sites:
- Independent base/head compiler diagnostic evidence:
- Eligible scope fully reviewed (yes/no):
- Expected findings (head path, 1-based line, diagnostic code, symbol):
- Rationale and unresolved uncertainties:
- Status (reviewed / candidate):

An empty expected array means the entire eligible scope was reviewed and no
supported new error was found. Unknown is null, not an empty array.
A partial inspection is a candidate. Do not guess line numbers or diagnostic
codes. Do not run untrusted upstream scripts outside an isolated environment.

## Acceptance

Freeze labels before consulting BranchLens output. Use the evaluator and
report precision, recall, incomplete reports and unscored cases according
to README.md in this directory. A pilot with no positive cases cannot
establish precision or recall. The reviewer may request a second reviewer
for uncertain cases. No release accuracy claim until the stated gate is met.
