# Prospective compiler comparison

## Import resolution replay

The [new replay](import-replay.json) uses the same 23 PRs, 35 snapshots and 14 scoreable labels. All ten regenerated dependency lock hashes and all on-disk TypeScript diagnostics matched the frozen records. This is a regression comparison on known cases. It supplies no new independent evidence of precision.

| Dependency inputs | Original incomplete | Replay incomplete | Replay abstention rate |
| --- | ---: | ---: | ---: |
| No installed declarations | 23 | 22 | 95.65% |
| Separate declarations per revision | 14 | 9 | 39.13% |

With per-revision declarations, unresolved imports fell from 11 PRs to four. The four defu reviews now resolve installed packages and directory imports. The three mitt reviews use the declared source entry where generated types are absent. Two mitt cases still abstain due to JavaScript changes or new diagnostics. The other incomplete cases are two ky reviews, one p-queue review and four consola reviews. Predictions stayed identical in both modes. The precision gate still fails.

The four consola PRs import `printj` without listing it in package.json or the lockfile. The [separate experiment](supplement-results.json) supplies the published declarations for `printj@1.3.1` to private copies of the declaration trees. All four imports resolve. Three reviews complete and #434 still has a test diagnostic. This version is hypothetical and does not count toward either row. To reproduce after the standard replay run `python evaluation/tsc/supplement.py`. It uses the same install sandbox with lifecycle scripts disabled and a pinned integrity hash. The scanner never fetches unknown imports.

## Original baseline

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

All 35 distinct snapshots used real files on disk. Bubblewrap isolated package installation from the checkout and home directory. Only dependency metadata and available pnpm lockfiles were staged for installation. Network access was available to fetch packages. Lifecycle scripts were disabled. The 10 distinct install inputs were cached by SHA-256 and all installed successfully. Consola, defu and ofetch used frozen pnpm locks. Ky, mitt and p-queue lacked upstream locks. The seven npm lockfiles in [npm-locks](npm-locks) were reconstructed from the filtered manifests using npm 11.21.3 with `--package-lock-only --before=2026-12-13T14:06:00Z` and the original install flags. Each file is named by its dependency input hash. All seven match the SHA-256 digests recorded in [compiler.json](compiler.json). The replay checks all ten lock hashes before installation and uses npm ci for those seven inputs. Start with an empty tsc-work directory when replacing a stale installation.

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
python evaluation/tsc/verify_reference.py
```

Compare the diagnostics and lock hashes with the frozen reference before replaying. If they differ, investigate and label the new run separately. The replay always reads the committed labels.

```sh
python evaluation/tsc/scan.py > comparison.json
```

The minimum for the precision check is 20 labelled predictions. It uses the unrounded lower endpoint of a two-sided Wilson 95% interval, strictly above 0.90. Findings within a PR may be correlated. The interval does not address sampling bias or uncertain labels.

## Public Action declaration replay

[Per-PR results](auto-results.json) use the same frozen sample and labels as the import resolution replay. With automatic declaration preparation 15 of 23 reviews were incomplete (65.22%), compared with 22 of 23 without installed declarations and 9 of 23 with separately provisioned dependency trees.

- Twelve pairs had supported locks. All four defu and four ofetch reviews became complete. Four consola reviews still lacked printj.
- Eleven ky, mitt and p-queue pairs lacked committed locks. Automatic mode marks all eleven incomplete, including mitt #103, which previously had no reported gap.
- Predictions were identical across all 23 comparisons to the no-declarations baseline. Fourteen PRs had usable labels. One true positive and zero false positives give a Wilson 95% lower bound of 20.65%. The precision gate fails.

After fetching the fixed sample, run `python evaluation/tsc/auto.py > auto-results.json` from the checkout root in a disposable, credential-free environment. This measures the planner, archive reader and compiler directly. The recorded replay reused 123 verified registry downloads and rechecked their hashes. It does not measure Action latency or registry availability. CI exercises the container and download path separately on a test fixture.

## Approved snapshots on lockless revisions

The [combined replay](snapshot-results.json) covers the same 23 PRs. Direct lockfile preparation handled 12. Nine approved manifest snapshots covered both revisions of all 11 lockless pairs. These approvals were built from the original benchmark dependency trees. They simulate an operator who has provisioned matching inputs in advance. Users without those approvals should expect the previous auto-mode limitations.

| Provisioning | Complete | Incomplete | Abstention rate |
| --- | ---: | ---: | ---: |
| Public lockfile preparation alone | 8 | 15 | 65.22% |
| With approved snapshots | 14 | 9 | 39.13% |

The six additional complete reports are two ky, one mitt and three p-queue reviews. Four consola reviews still lack printj. The other five report changed JavaScript or new compiler errors. Every prediction stayed the same. Only one labelled finding exists and the precision gate fails.

After preparing the original tsc-work reference and declaration trees, run `python evaluation/tsc/snapshots.py > replay.json` from the same disposable checkout. Snapshot archives are generated in a temporary directory. They are excluded from the published results. Results measure the compiler and preparation logic with verified downloads, independently of Action timing. See the [additional frozen sample](extension/README.md) for a separate reference comparison.

## Reliability gate

[Combined 37-PR results](reliability-results.json) use separately approved dependency trees for each exact manifest and lock input. Run `python evaluation/tsc/reliability.py` after preparing the original reference trees and fetching the extension commits. This represents provisioned coverage. It does not predict coverage from automatic registry downloads.

17 of 37 analyses remain incomplete (45.95%). Eight lack undeclared printj, seven have new diagnostics outside the findings and two include unsupported JavaScript. A strict under-10% gate would permit at most three incomplete results. Only one labelled positive and one prediction exist among 20 scored PRs. Both 95% Wilson lower bounds are 20.65%. Coverage and precision fail. The seven [API challenge pairs](api/README.md) and the [review pool](../review/README.md) remain separate.

Use `evaluate_accuracy.py --require-coverage --require-release-precision MANIFEST` with an independent labelled manifest. Recall includes missed expected sites on abstentions. Zero expected positives gives undefined recall. Precision remains undefined with no predictions.
