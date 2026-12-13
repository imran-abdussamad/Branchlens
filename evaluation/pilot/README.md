# Real pull request pilot

**Release check failed.** BranchLens returned zero findings across 21 public pull requests. Both labelled broken references were missed. Precision is undefined (0/0), recall is 0/2 and all 21 reports were incomplete. Zero false positives here provides no assurance about precision.

| Project | PRs | Expected sites | Matches | False positives | Misses | Incomplete |
|---|---:|---:|---:|---:|---:|---:|
| developit/mitt | 9 | 0 | 0 | 0 | 0 | 9 |
| alexreardon/tiny-invariant | 4 | 0 | 0 | 0 | 0 | 4 |
| sindresorhus/p-queue | 8 | 2 | 0 | 0 | 2 | 8 |

## Evidence and limitations

The [manifest](manifest.json) links the PRs and records each merge base, PR head and labelling rationale. These are convenience samples of library changes, with a single AI review of the diffs and selected source files. The first pass labelled all cases negative. During source review, before reading the first run's predictions, I corrected the label for [p-queue #234](https://github.com/sindresorhus/p-queue/pull/234) and reran the evaluator. The class replaces EventEmitter with EventTarget but leaves [two existing calls](https://github.com/sindresorhus/p-queue/blob/66be14bd7791bd504d441cf4f849771139dabf37/source/index.ts#L756-L766) to off and on. Neither method is inherited from EventTarget. Both are labelled as removed references even though the original methods came from a dependency.

Labels cover existing callers in configured TypeScript source, excluding downstream consumers and runtime-only changes. They remain provisional pending independent human review. All positives come from one change. Do not use this pilot to estimate general accuracy or as a held-out release set after tuning.

Every scan reported missing vendor/lib.d.ts. The positive case also lacked the inherited tsconfig and eventemitter3 declarations. These gaps limit attribution. Resolve the compiler and dependency inputs, rerun this pilot, then use a separate, independently reviewed sample with more breaking changes. Report incomplete cases alongside precision and recall.

## Reproduction

Evaluated commit 83a5781740429534d07c9d10aa0eb68e52af989f with Python 3.12.16, Node 24.24.0, Git and no installed target dependencies. Run from the repository root in a disposable checkout with its Python requirements installed. The fetch script creates bare repositories in corpus/. No target code is executed.

```sh
unset BRANCHLENS_DEPENDENCY_ROOT
python evaluation/pilot/fetch.py
python evaluate_accuracy.py evaluation/pilot/manifest.json --require-release-precision > pilot-run.json
```

Expected exit code 1. The strict gate requires measurable precision above 90%. [Results](results.json) preserve findings, gaps and timings with local paths normalized. Timings vary by machine. Scores use exact path, line and rule matches. Incomplete scans count as abstentions and any missed sites still count as false negatives.
