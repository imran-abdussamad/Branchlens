# Independent validation pool

No reviewer is assigned. There are no human verdicts yet. Share only [the instructions](REVIEWER.md) and [the form](review.csv) for review. The packet adds seven actual API study PRs to 48 newly mined candidates. It contains no scanner output, category labels or expected verdicts.

## Frozen selection

The candidate manifest records exact pairs from nine local Git history pools. It excludes base and head IDs from previous studies and skips known PR URLs. Selection uses commit titles and paths. The first-parent history supplies up to three examples per category per repository. For a breaking change use the commit and its first parent. For a revert or a later type fix, take the preceding change to affected TypeScript source and its own first parent. A trigger can be unrelated to the earlier change, so none of these signals establishes a positive. Commit pairs with PR links may differ from the original PR comparison.

The 48 candidates include 18 breaking-change signals, 26 type-fix signals and four revert signals. The 32 development pairs and 16 reserved pairs use different repositories in this pool. Older studies used other commits from these repositories. Keep the reserved pairs from valtio, zustand and tinybench out of development scans and tuning. Use them once after freezing the scanner and collecting independent verdicts. A convenience sample enriched for positives cannot estimate traffic prevalence.

The first development tranche uses the two npm projects ky and p-queue. Take all pairs with the same dependency input key at base and head where that key is shared by at least two pairs. This selects seven comparisons before looking at compiler outcomes. Keep missing reference labels separate from clean results and count incomplete reviews over the entire tranche. Do not pool constructed test clients into these metrics.

## Reference procedure

Use a disposable Linux environment with the parent TypeScript benchmark prerequisites. Run `python evaluation/review/fetch_development.py` to fetch only the frozen development pairs. From a clean checkout run `python evaluation/review/reference.py` then inspect tsc-work/mined/reference.json before running `python evaluation/review/replay.py`. Reference generation uses sandboxed dependencies and the TypeScript CLI first on configured source, then on source plus test with the project root made explicit. The scanner replay checks both diagnostic sets and lock hashes against the committed evidence. Changes in an unlocked npm resolution require fresh review. The compiler verdicts are provisional until independently reviewed.

All seven configured programs compiled cleanly. With tests included, one pair lacked module resolution and was excluded from scoring. The other six showed no confirmed broken existing callers. These are negative controls and cannot by themselves support precision or recall claims.

## Development replay

The [first run](before.json) used the pinned compiler and direct relative output mapping. Five of seven reviews were incomplete. Three ky pairs could not resolve the project's own export in test-d. Retrying with TypeScript's module resolver and the predicted declaration filenames resolved all three imports while preserving export restrictions. Two reviews completed. The third still has new compiler errors.

The [rerun](results.json) has three incomplete reviews out of seven (42.86%). It fails the under-10% criterion. All three report new test diagnostics. Six pairs were scoreable and none had a predicted or reference caller break. Precision and recall are undefined. These are development cases used to fix resolution. The held-out pairs have not been scanned.
