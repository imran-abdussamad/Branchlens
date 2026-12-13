# Prospective compiler comparison

**Precision gate failed.** BranchLens identified the only confirmed broken caller in both runs. The two runs cover the same PRs. They supply one distinct labelled prediction. Its 95% Wilson interval is 20.65% to 100%. There is insufficient evidence for the precision claim.

| Mode | Complete | Incomplete | Abstention rate | Scored PRs | TP / FP / FN |
|---|---:|---:|---:|---:|---:|
| Without installed declarations | 0 | 23 | 100% | 14 | 1 / 0 / 0 |
| Per-revision installed declarations | 9 | 14 | 60.87% | 14 | 1 / 0 / 0 |

A scan can report a finding and still be incomplete. No failed installation or scanner invocation was removed. The 39.13 percentage point decrease is a paired comparison on this particular sample. The under-10% goal remains unmet. This experiment uses different PRs from the previous 200-case study.

| Library | Sample | Incomplete without types | Incomplete with types |
|---|---:|---:|---:|
| consola | 4 | 4 | 4 |
| defu | 4 | 4 | 4 |
| ky | 4 | 4 | 2 |
| mitt | 3 | 3 | 3 |
| ofetch | 4 | 4 | 0 |
| p-queue | 4 | 4 | 1 |

The [per-PR results](results.json) list predictions, gap counts and the first gap. With declarations, 11 reports still showed import resolution issues, two flagged previously unexplained test diagnostics, and one reported unsupported JavaScript changes.

## Protocol and exclusions

The [selection plan and 23 pairs](https://github.com/imran-abdussamad/Branchlens/tree/ba5dc599ab0a9e9ca6a7b9f8dc2a830e05885ce7/evaluation/tsc) were committed before measurement. The sample uses six libraries and excludes the previous 200 head commits. The [compiler evidence and labels](https://github.com/imran-abdussamad/Branchlens/tree/a9fd1ac85f42e63c0046e5bfefb4e4d8c77de029/evaluation/tsc) were committed before running BranchLens. All 23 PRs stayed in both abstention denominators. This convenience sample is too small to establish population accuracy.

All 35 distinct snapshots used real files on disk. Bubblewrap isolated package installation from the checkout and home directory. Only dependency metadata and available pnpm lockfiles were staged for installation. Network access was available to fetch packages. Lifecycle scripts were disabled. The 10 distinct install inputs were cached by SHA-256 and all installed successfully. Consola, defu and ofetch used frozen pnpm locks. Ky, mitt and p-queue lacked locks. Their npm resolutions can drift. [Compiler records](compiler.json) include the lock digests. An exact historical environment cannot be assumed.

Each distinct revision ran the trusted TypeScript 5.9.3 CLI with `--noEmit --pretty false --project tsconfig.json` under a read-only mount with networking disabled. Composite projects used a temporary build-info file. The reference and BranchLens share a compiler version. Reference labels use the independent on-disk program and CLI diagnostics, without BranchLens resolution or matching code. Files outside the configured compiler program are not certified clean.

Diagnostics were matched as a multiset by path, source text, column, code and message to account for shifted lines. Review the [added and removed diagnostics](labels.json) before scoring. Null expectations mark unresolved reference projects, while an empty list means no new in-scope diagnostic. Four consola, four defu and one mitt PR had unresolved imports in both revisions. They remain in the operational denominator but are excluded from accuracy scoring. The only new compiler error was [p-queue #105, line 255](https://github.com/sindresorhus/p-queue/blob/708b42d2b04d4f73ebe64c0101f184313e34097d/source/index.ts#L255). An existing enqueue call now passes a resolver function where partial options are expected. An older diagnostic was present on both sides.

## Reproduction

Use a clean disposable Linux checkout with Node 24, Python 3.12, Git, Bubblewrap, unshare and unprivileged user namespaces. Start at the repository root. Keep work files and installed packages out of Git.

```sh
npm ci --prefix vendor --ignore-scripts
npm install --prefix harness --ignore-scripts --no-audit --no-fund pnpm@10.33.4
python evaluation/tsc/fetch.py
python evaluation/tsc/disk.py
python evaluation/tsc/diff.py > diagnostics.json
```

Compare the diagnostics and lock hashes with the frozen reference before replaying. If they differ, investigate and label the new run separately. The replay always reads the committed labels.

```sh
python evaluation/tsc/scan.py > comparison.json
```

The minimum for the precision check is 20 labelled predictions. It uses the unrounded lower endpoint of a two-sided Wilson 95% interval, strictly above 0.90. Findings within a PR may be correlated. The interval does not address sampling bias or uncertain labels.
