# Step 2 coverage rerun

**Hold the release.** The scanner found all three original sites, including the previously missed ky call. It also found 55 broken test calls that the original labels excluded. The strict original score counts these as false positives. All 200 reports were incomplete, up from 165 in the earlier experiment. The rerun adds test files and uses more shared declaration sets, so the incomplete counts have different inputs.

| Labels | Matched | Unmatched predictions | Missed | Precision | Recall | Incomplete |
|---|---:|---:|---:|---:|---:|---:|
| Original | 3 | 55 | 0 | 5.17% | 100% | 200/200 |
| Extended after review | 58 | 0 | 0 | 100% | 100% | 200/200 |

Only two PRs generated findings. Neither result establishes general precision above 90%. In 59 reports the only gap was unverified dependency parity. The other 141 had additional gaps or other limitations. Commit 6750b453a3f13a2bdec284f7e4d19c541225aab8 contains the scanner changes. The per-revision mode has regression tests but was not used for these shared experimental inputs.

## Interpretation

This is a development rerun of the original 200 PRs, not a fresh independent validation set. The original labels remain unchanged. The first 21 labels largely considered configured source only. They omit tests on a PR that changes the superclass of PQueue. The remaining 179 use a separate compiler-assisted screen with no second human reviewer. Both known positive PRs informed implementation. Treat every score as descriptive.

The newly covered [ky caller](https://github.com/sindresorhus/ky/blob/5a9bc3133a4027e5bf6da8a09ad3afd207410fc8/test/hooks.ts#L1394-L1397) is outside the configured source roots. TypeScript reports the incompatible parser at the property, and the scorer expects the start of the enclosing call at line 1394.

### Additional test coverage

[p-queue #234](https://github.com/sindresorhus/p-queue/pull/234) replaces EventEmitter with EventTarget. The two stale source references were already labelled. After seeing extra predictions, I separately enumerated test references to the removed API in the unchanged test files. The supplemental list contains 55 lines. Standalone TypeScript 5.9.3 reported missing-property diagnostics on zero of those lines at the base and all 55 at the head. This checks the newly observed sites and does not prove the absence of additional misses.

The expanded score applies this supplement only to p-queue #234. It is post hoc and heavily concentrated in one PR. Do not use it to claim release accuracy. [Results](results.json) preserve the original exact-site comparisons and the rescored PR separately.

### Inputs and limitations

The scan uses the same 200 commit pairs as [Step 2](../step2/manifest.json). Nine locked sets supply declarations for ten projects. The remaining two use no external declarations. These sets are fixed experiments, not the exact dependency graph of each commit. BranchLens intentionally counts every shared set as incomplete. A scan with only that warning is still included in the incomplete count. An increase in incomplete reports can also reflect newly checked tests. Production needs trustworthy per-revision dependency snapshots and independently reviewed cases before rollout.

### Reproduction

Run in a disposable BranchLens checkout with Node 24, Python 3.12, Git and the Python requirements installed. The fetch script prepares bare repositories. No target project code is installed or run.

```sh
npm ci --ignore-scripts --prefix vendor
python evaluation/step2/fetch.py
for pack in evaluation/coverage/packs/*/; do
  npm ci --prefix "$pack" --ignore-scripts --omit=optional --legacy-peer-deps --no-audit --no-fund
done
python evaluation/coverage/check_queue.py
node evaluation/coverage/verify_queue.cjs
python evaluation/coverage/replay.py --jobs 4 > coverage.json
```

The last command exits unsuccessfully if fewer than 20 original predictions are labelled, the two-sided 95% Wilson lower bound is at most 90%, recall is undefined or below 80%, or 10% or more of reports are incomplete. It does not use the supplemental score to pass the gate.
